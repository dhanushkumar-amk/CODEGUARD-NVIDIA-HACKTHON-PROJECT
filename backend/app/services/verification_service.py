"""
Verification Service.
Orchestrates automated verification of AI-generated fixes against axe-core accessibility
checks and regression test suites inside isolated ephemeral sandboxes.
Measures baseline compliance, per-fix delta improvements, and combined holistic scores.
"""
import asyncio
import logging
from pathlib import Path
import time
from typing import Any, Dict, List, Optional

from app.config import settings
from app.models.schemas import (
    PipelineStage,
    ProposedFix,
    RepairAttempt,
    ScanReport,
    VerificationResult,
    Violation,
)
from app.services.axe_runner_service import (
    ensure_playwright_installed,
    run_axe_check,
)
from app.services.fix_applier_service import (
    apply_and_prepare_fix,
    apply_fix_to_file,
    read_file_from_sandbox,
)
from app.services.test_runner_service import run_test_suite
from app.services.sandbox_client import (
    destroy_sandbox,
    run_command,
    upload_files,
)
from app.services.sandbox_orchestrator import (
    get_base_sandbox,
    get_or_create_base_sandbox,
    install_dependencies,
    prepare_verification_sandbox,
)
from app.state import get_scan, update_scan

logger = logging.getLogger(__name__)


async def _notify_verification_progress(
    scan_id: str,
    progress: int,
    message: str,
    data: Optional[Dict[str, Any]] = None,
) -> None:
    """Helper to broadcast WebSocket progress for verification stages."""
    try:
        from app.routers.websocket import broadcast_progress

        await broadcast_progress(
            scan_id=scan_id,
            stage=PipelineStage.VERIFYING.value,
            progress=progress,
            message=message,
            data=data,
        )
    except Exception as exc:
        logger.debug(f"Failed to broadcast verification progress for {scan_id}: {exc}")


async def get_baseline_score(scan_id: str, repo_path: str) -> Optional[float]:
    """
    Runs axe-core against the clean unmodified baseline sandbox ONCE per scan.
    Caches the result in state.py under scan_id. If sandbox is unavailable, returns None
    to permit graceful degradation without interrupting the pipeline.

    Args:
        scan_id: Unique scan job identifier.
        repo_path: Path to the local repository clone.

    Returns:
        Baseline axe-core compliance score (0.0 - 100.0) or None if sandbox unavailable.
    """
    scan = get_scan(scan_id)
    cached_score = scan.get("overall_score_before") if scan else None
    if cached_score is not None:
        return float(cached_score)

    logger.info(f"Computing baseline axe-core compliance score for scan {scan_id}...")
    await _notify_verification_progress(
        scan_id=scan_id,
        progress=5,
        message="Computing baseline accessibility compliance score...",
    )

    try:
        base_sandbox_id = await get_or_create_base_sandbox(repo_path=repo_path, scan_id=scan_id)
        await ensure_playwright_installed(base_sandbox_id)

        axe_res = await run_axe_check(sandbox_id=base_sandbox_id, timeout=60, scan_id=scan_id)
        raw_score = axe_res.get("score")
        if raw_score is None:
            logger.warning("Baseline axe run unavailable for scan %s: %s", scan_id, axe_res.get("error"))
            if scan:
                scan["sandbox_available"] = False
            return None
        baseline_score = float(raw_score)

        if scan:
            scan["overall_score_before"] = baseline_score
            scan["baseline_axe_violations"] = axe_res.get("violations", [])
            scan["sandbox_available"] = True

        logger.info(f"Scan {scan_id} baseline score: {baseline_score}%")
        return baseline_score
    except Exception as exc:
        logger.warning("Unable to run baseline axe check for %s: %s", scan_id, exc)
        if scan:
            scan["sandbox_available"] = False
            scan["baseline_axe_violations"] = []
        return None


def _match_violation_in_axe(
    violation: Optional[Violation],
    axe_violations: List[Dict[str, Any]],
    fix: ProposedFix,
) -> bool:
    """
    Cross-references an identified CodeGuard violation against raw axe-core findings.
    Returns True if the targeted defect is still present in the axe audit output.
    """
    if not axe_violations:
        return False

    v_type = (violation.type if violation else "").lower()
    v_cat = (violation.category.value if violation and hasattr(violation.category, "value") else str(getattr(violation, "category", ""))).lower()
    file_name = Path(fix.file).name if fix.file else ""

    # Rule synonyms mapping
    rule_synonyms = {
        "color-contrast": ["color-contrast"],
        "image-alt": ["image-alt"],
        "label": ["label", "aria-label", "select-name"],
        "button-name": ["button-name", "link-name"],
        "heading-order": ["heading-order"],
        "tabindex": ["tabindex"],
        "landmark": ["landmark-one-main", "region"],
    }

    matching_rule_ids = set()
    for key, syns in rule_synonyms.items():
        if key in v_type or key in v_cat:
            matching_rule_ids.update(syns)
    if v_type:
        matching_rule_ids.add(v_type)

    for axe_v in axe_violations:
        axe_id = axe_v.get("id", "").lower()
        if axe_id in matching_rule_ids:
            # Check if any offending node matches the original snippet or selector
            nodes = axe_v.get("nodes", [])
            if not nodes:
                return True
            for node in nodes:
                html = (node.get("html") or "").lower()
                target = str(node.get("target") or "").lower()
                # Check snippet overlap against both original and fixed code
                if fix.original_lines and fix.original_lines.lower().strip() in html:
                    return True
                if fix.fixed_lines and fix.fixed_lines.lower().strip() in html:
                    return True
                if violation and violation.selector and violation.selector.lower() in target:
                    return True
                if file_name and file_name.lower() in target:
                    return True

    return False


async def verify_single_fix(
    fix: ProposedFix,
    repo_path: str,
    scan_id: str,
    base_score: Optional[float] = None,
) -> VerificationResult:
    """
    Applies a single ProposedFix into an isolated ephemeral sandbox, executes axe-core,
    runs the project's test suite if present, compares before/after delta, and destroys
    the sandbox immediately to conserve concurrency budget.

    Args:
        fix: ProposedFix to verify.
        repo_path: Cloned repository directory.
        scan_id: Associated scan identifier.
        base_score: Pre-computed baseline score (computed if None).

    Returns:
        VerificationResult detailing outcome, score delta, and test status.
    """
    baseline = base_score if base_score is not None else await get_baseline_score(scan_id, repo_path)
    if baseline is None:
        return VerificationResult(
            fix_id=fix.fix_id,
            violation_id=fix.violation_id,
            axe_score_before=None,
            axe_score_after=None,
            violation_still_present=None,
            tests_passed=None,
            test_status=None,
            verified=False,
            reason="sandbox unavailable",
            violations_resolved=False,
        )

    # 1. Apply fix in ephemeral verification sandbox
    try:
        prep_res = await apply_and_prepare_fix(fix=fix, repo_path=repo_path, scan_id=scan_id)
    except Exception as exc:
        logger.warning(f"Verification skipped for fix {fix.fix_id} due to sandbox error: {exc}")
        return VerificationResult(
            fix_id=fix.fix_id,
            violation_id=fix.violation_id,
            axe_score_before=baseline,
            axe_score_after=baseline,
            violation_still_present=None,
            tests_passed=None,
            test_status=None,
            verified=False,
            reason="sandbox unavailable" if "sandbox" in str(exc).lower() else f"fix_application_failed: {exc}",
            violations_resolved=False,
        )

    if prep_res.get("status") == "failed":
        logger.warning(f"Verification skipped for fix {fix.fix_id}: {prep_res.get('error')}")
        return VerificationResult(
            fix_id=fix.fix_id,
            violation_id=fix.violation_id,
            axe_score_before=baseline,
            axe_score_after=baseline,
            violation_still_present=True,
            tests_passed=None,
            verified=False,
            reason=f"fix_application_failed: {prep_res.get('error')}",
            violations_resolved=False,
        )

    sandbox_id = prep_res["sandbox_id"]

    try:
        # 2. Run axe-core verification in sandbox
        axe_res = await run_axe_check(sandbox_id=sandbox_id, timeout=60, scan_id=scan_id)
        if axe_res.get("score") is None:
            return VerificationResult(
                fix_id=fix.fix_id,
                violation_id=fix.violation_id,
                axe_score_before=baseline,
                axe_score_after=None,
                violation_still_present=None,
                tests_passed=None,
                test_status=None,
                verified=False,
                reason=f"axe_check_failed: {axe_res.get('error', 'unknown error')}",
                violations_resolved=False,
                sandbox_id=sandbox_id,
            )
        after_score = float(axe_res.get("score") if axe_res.get("score") is not None else baseline)

        # 3. Cross-reference violation presence
        scan = get_scan(scan_id)
        violation = None
        if scan and scan.get("violations"):
            for v in scan["violations"]:
                if v.id == fix.violation_id:
                    violation = v
                    break

        raw_axe_violations = axe_res.get("violations", [])
        still_present = _match_violation_in_axe(violation, raw_axe_violations, fix)

        # 4. Run project regression test suite if present
        test_run_res = await run_test_suite(sandbox_id=sandbox_id, repo_path=repo_path, timeout=60)
        tests_passed: Optional[bool] = None
        test_status: Optional[str] = test_run_res.status

        if test_run_res.status == "passed":
            tests_passed = True
        elif test_run_res.status == "failed":
            tests_passed = False
        else:
            tests_passed = None

        # 5. Determine verification verdict
        violation_cleared = (not still_present) and (after_score >= baseline)
        no_regressions = test_status in {"passed", "no_tests_found"}

        verified = violation_cleared and no_regressions

        reason: Optional[str] = None
        if not verified:
            if tests_passed is False:
                reason = "regression_tests_failed"
            elif not no_regressions:
                reason = "regression_tests_inconclusive"
            elif still_present:
                reason = "violation_still_present_in_audit"
            elif after_score < baseline:
                reason = "accessibility_score_regressed"
            else:
                reason = "no_measurable_improvement"

        logger.info(
            f"Fix {fix.fix_id} verification result: verified={verified} "
            f"(before={baseline}%, after={after_score}%, cleared={not still_present}, "
            f"test_status={test_status}, reason={reason})"
        )

        return VerificationResult(
            fix_id=fix.fix_id,
            violation_id=fix.violation_id,
            axe_score_before=baseline,
            axe_score_after=after_score,
            violation_still_present=still_present,
            tests_passed=tests_passed,
            test_status=test_status,
            verified=verified,
            reason=reason,
            violations_resolved=not still_present,
            sandbox_id=sandbox_id,
        )

    finally:
        # Guaranteed cleanup of this fix's ephemeral sandbox
        try:
            await destroy_sandbox(sandbox_id)
        except Exception as exc:
            logger.debug(f"Error releasing verification sandbox {sandbox_id}: {exc}")


async def verify_all_fixes(scan_id: str) -> List[VerificationResult]:
    """
    Verifies all proposed fixes in parallel sandboxes bounded by SANDBOX_MAX_CONCURRENT.
    Streams real-time WebSocket progress and updates state.py. If sandboxes are unavailable,
    gracefully marks all fixes as 'proposed, not verified' without failing the scan.

    Args:
        scan_id: Unique scan job identifier.

    Returns:
        List of VerificationResult objects.
    """
    scan = get_scan(scan_id)
    if not scan:
        logger.warning(f"Scan {scan_id} not found in state store.")
        return []

    repo_path = scan.get("repo_path")
    if not repo_path:
        logger.warning(f"No repo_path for scan {scan_id}")
        return []

    all_fixes: List[ProposedFix] = scan.get("fixes", [])
    eligible_fixes = [f for f in all_fixes if getattr(f, "status", "proposed") != "failed"]

    if not eligible_fixes:
        logger.info(f"No eligible fixes to verify for scan {scan_id}")
        scan["verification_results"] = []
        return []

    # 1. Obtain baseline score once
    baseline_score = await get_baseline_score(scan_id, repo_path)

    # Graceful degradation if sandbox environment is unavailable
    if baseline_score is None:
        logger.info(f"Sandbox verification unavailable for scan {scan_id}. Marking all fixes as proposed, not verified.")
        unverified_results = [
            VerificationResult(
                fix_id=fix.fix_id,
                violation_id=fix.violation_id,
                axe_score_before=None,
                axe_score_after=None,
                violation_still_present=None,
                tests_passed=None,
                test_status=None,
                verified=False,
                reason="sandbox unavailable",
                violations_resolved=False,
            )
            for fix in eligible_fixes
        ]
        scan["verification_results"] = unverified_results
        scan["overall_score_before"] = None
        scan["overall_score_after"] = None
        await _notify_verification_progress(
            scan_id=scan_id,
            progress=100,
            message=f"Sandbox verification unavailable — {len(eligible_fixes)} fixes proposed (unverified).",
        )
        return unverified_results

    total_count = len(eligible_fixes)
    logger.info(f"Starting verification of {total_count} fixes for scan {scan_id}...")

    # Reserve 1 sandbox slot for active baseline sandbox to avoid quota exhaustion
    max_workers = max(1, settings.SANDBOX_MAX_CONCURRENT - 1)
    semaphore = asyncio.Semaphore(max_workers)
    from app.services.fixer_service import generate_fix

    diagnostic_records = {
        item.id: item for item in (scan.get("diagnosed_violations") or [])
    }
    retry_feedback = {
        "regression_tests_failed": "The repository regression tests failed.",
        "violation_still_present_in_audit": "The target accessibility violation was still present.",
        "accessibility_score_regressed": "The accessibility score declined.",
    }
    remaining_retries = 5
    revision_slot = asyncio.Semaphore(1)
    replacements: Dict[str, ProposedFix] = {}
    results: List[VerificationResult] = []
    completed_count = 0
    confirmed_count = 0
    failed_count = 0
    lock = asyncio.Lock()

    async def verify_worker(fix: ProposedFix):
        nonlocal completed_count, confirmed_count, failed_count, remaining_retries
        async with semaphore:
            attempts: List[RepairAttempt] = []

            async def verify(candidate: ProposedFix, number: int) -> VerificationResult:
                res = await verify_single_fix(candidate, repo_path, scan_id, baseline_score)
                outcome = "verified" if res.verified else "unverified"
                attempts.append(RepairAttempt(number=number, outcome=outcome, reason=res.reason))
                await _notify_verification_progress(
                    scan_id,
                    int(10 + completed_count / total_count * 75),
                    f"{candidate.file} · Attempt {number} {outcome}",
                    {"repair_attempt": {"file": candidate.file, **attempts[-1].model_dump()}},
                )
                return res

            res = await verify(fix, 1)
            diagnosis = diagnostic_records.get(fix.violation_id)
            feedback = retry_feedback.get(res.reason or "")
            if not res.verified and diagnosis and feedback and remaining_retries:
                remaining_retries -= 1
                async with revision_slot:
                    try:
                        revised = await generate_fix(
                            diagnosis, repo_path, scan_id, verification_feedback=feedback
                        )
                    except Exception:
                        logger.exception("Could not revise fix %s", fix.fix_id)
                        revised = None
                if revised and revised.status == "proposed" and revised.diff != fix.diff:
                    revision_result = await verify(revised, 2)
                    if revision_result.verified:
                        replacements[fix.fix_id] = revised
                        res = revision_result
                else:
                    attempts.append(RepairAttempt(
                        number=2, outcome="skipped", reason="No distinct valid revision"
                    ))
                    await _notify_verification_progress(
                        scan_id,
                        int(10 + completed_count / total_count * 75),
                        f"{fix.file} · Revision produced no distinct valid patch",
                        {"repair_attempt": {"file": fix.file, **attempts[-1].model_dump()}},
                    )

            res.attempts = attempts
            async with lock:
                results.append(res)
                completed_count += 1
                if res.verified:
                    confirmed_count += 1
                else:
                    failed_count += 1
                await _notify_verification_progress(
                    scan_id,
                    int(10 + completed_count / total_count * 75),
                    f"Checked {completed_count}/{total_count} fixes · {confirmed_count} verified · {failed_count} unverified",
                )

    await asyncio.gather(*(verify_worker(fix) for fix in eligible_fixes))
    scan["fixes"] = [replacements.get(fix.fix_id, fix) for fix in all_fixes]

    # Save to state
    scan["verification_results"] = results
    return results


async def calculate_overall_improvement(scan_id: str) -> Dict[str, Any]:
    """
    Computes holistic repository improvement. If sandboxes are unavailable, returns None scores
    without making up numbers, and cleanly finishes the pipeline.
    """
    scan = get_scan(scan_id)
    if not scan:
        return {
            "score_before": None,
            "score_after": None,
            "improvement_points": None,
            "fixes_verified": 0,
            "fixes_failed": 0,
            "fixes_skipped": 0,
        }

    repo_path = scan.get("repo_path")
    raw_before = scan.get("overall_score_before")
    baseline_score = float(raw_before) if raw_before is not None else None
    v_results: List[VerificationResult] = scan.get("verification_results", [])
    all_fixes: List[ProposedFix] = scan.get("fixes", [])

    # If sandbox was unavailable or baseline is None, gracefully complete without combined run
    if baseline_score is None:
        scan["overall_score_before"] = None
        scan["overall_score_after"] = None
        scan["status"] = "completed"
        scan["progress"] = 100

        report: Optional[ScanReport] = scan.get("report")
        if report:
            report.overall_score_before = None
            report.overall_score_after = None
            report.verification_results = v_results
            report.status = "completed"

        completion_msg = (
            f"Audit completed: {len(all_fixes)} remediation fixes proposed. "
            "Sandbox verification was unavailable; fixes marked proposed (unverified)."
        )
        try:
            from app.routers.websocket import broadcast_progress
            await broadcast_progress(
                scan_id=scan_id,
                stage=PipelineStage.COMPLETED.value,
                progress=100,
                message=completion_msg,
                data={
                    "score_before": None,
                    "score_after": None,
                    "improvement_points": None,
                    "fixes_verified": 0,
                    "sandbox_available": False,
                },
            )
        except Exception:
            pass

        return {
            "score_before": None,
            "score_after": None,
            "improvement_points": None,
            "fixes_verified": 0,
            "fixes_failed": 0,
            "fixes_skipped": len(all_fixes),
            "sandbox_available": False,
        }

    # Identify successfully verified fixes
    verified_fix_ids = {vr.fix_id for vr in v_results if vr.verified}
    verified_fixes = [f for f in all_fixes if f.fix_id in verified_fix_ids]

    final_score = baseline_score
    combined_sandbox_id: Optional[str] = None

    if verified_fixes and repo_path:
        logger.info(f"Applying all {len(verified_fixes)} verified fixes for combined final score evaluation...")
        await _notify_verification_progress(
            scan_id=scan_id,
            progress=90,
            message="Calculating final combined accessibility score...",
        )

        try:
            # Provision combined sandbox
            combined_sandbox_id = await prepare_verification_sandbox(
                repo_path=repo_path,
                scan_id=scan_id,
                fix_id="combined_all_verified",
            )

            # Ensure dependencies are available in the combined sandbox
            await install_dependencies(
                sandbox_id=combined_sandbox_id,
                repo_path=repo_path,
                scan_id=scan_id,
            )

            # Apply all verified fixes in order
            for fix in verified_fixes:
                try:
                    file_content = await read_file_from_sandbox(combined_sandbox_id, fix.file)
                    patched = apply_fix_to_file(file_content, fix)
                    await upload_files(combined_sandbox_id, {fix.file: patched})
                except Exception as patch_err:
                    logger.warning(f"Could not apply fix {fix.fix_id} in combined sandbox: {patch_err}")

            # Run final combined axe-core audit
            axe_res = await run_axe_check(sandbox_id=combined_sandbox_id, timeout=60, scan_id=scan_id)
            if axe_res.get("score") is not None:
                final_score = float(axe_res["score"])

        except Exception as exc:
            logger.error(f"Error calculating combined score for scan {scan_id}: {exc}", exc_info=True)
        finally:
            if combined_sandbox_id:
                try:
                    await destroy_sandbox(combined_sandbox_id)
                except Exception:
                    pass

    improvement_points = round(final_score - baseline_score, 2)
    fixes_verified_count = len(verified_fixes)
    fixes_failed_count = sum(1 for vr in v_results if not vr.verified and "skipped" not in (vr.reason or ""))
    fixes_skipped_count = len(all_fixes) - len(v_results)

    # Update scan report and state
    scan["overall_score_after"] = final_score
    scan["status"] = "completed"
    scan["progress"] = 100

    report: Optional[ScanReport] = scan.get("report")
    if report:
        report.overall_score_before = baseline_score
        report.overall_score_after = final_score
        report.verification_results = v_results
        report.status = "completed"

    completion_msg = (
        f"Audit completed: Accessibility score improved from {baseline_score}% to {final_score}% "
        f"(+{improvement_points} pts). {fixes_verified_count}/{len(all_fixes)} fixes verified."
    )

    try:
        from app.routers.websocket import broadcast_progress

        await broadcast_progress(
            scan_id=scan_id,
            stage=PipelineStage.COMPLETED.value,
            progress=100,
            message=completion_msg,
            data={
                "score_before": baseline_score,
                "score_after": final_score,
                "improvement_points": improvement_points,
                "fixes_verified": fixes_verified_count,
            },
        )
    except Exception:
        pass

    logger.info(f"Scan {scan_id} final outcome: {completion_msg}")

    return {
        "score_before": baseline_score,
        "score_after": final_score,
        "improvement_points": improvement_points,
        "fixes_verified": fixes_verified_count,
        "fixes_failed": fixes_failed_count,
        "fixes_skipped": fixes_skipped_count,
    }
