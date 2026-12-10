"""Durable multi-agent state machine orchestrator for CodeGuard V2.

Coordinates: DETECT -> DIAGNOSE -> REPAIR -> VERIFY -> REVIEW
with PostgreSQL/SQLite stage checkpointing, typed RepairBrief handoffs,
and a bounded verification-driven repair loop (max 1 revision/finding, 5/scan).
"""
import asyncio
import logging
from typing import Any, Dict, List, Optional, Tuple

from app.config import settings
from app.db.repository import (
    create_or_update_scan,
    get_scan_row,
    mark_stage_completed,
    save_findings,
    save_patch_attempt,
    save_verification_result,
    update_scan_fields,
)
from app.models.schemas import (
    DiagnosedViolation,
    FailureCategory,
    ProposedFix,
    RepairBrief,
    VerificationResult,
    Violation,
    ViolationCategory,
)
from app.services.aggregator_service import build_scan_report
from app.services.detector_service import detect_violations
from app.services.diagnosis_service import diagnose_all
from app.services.explainer_service import generate_all_explanations
from app.services.fixer_service import generate_all_fixes, generate_fix, get_fix_context
from app.services.llm_client import _scan_usage, get_scan_usage_stats
from app.services.report_formatter_service import (
    generate_executive_summary,
    save_report_files,
)
from app.services.sandbox_orchestrator import cleanup_scan_sandboxes
from app.services.verification_service import (
    calculate_overall_improvement,
    get_baseline_score,
    verify_all_fixes,
    verify_single_fix,
)
from app.state import get_scan, scans, update_scan

logger = logging.getLogger(__name__)

PIPELINE_STAGES = ("detect", "diagnose", "repair", "verify", "review")


def build_repair_brief(diagnosed: DiagnosedViolation, repo_path: str) -> RepairBrief:
    """Build a typed RepairBrief from a diagnosed violation."""
    ctx = get_fix_context(
        repo_path=repo_path,
        file=diagnosed.file,
        line=diagnosed.line,
        snippet=diagnosed.context_snippet,
    )
    return RepairBrief(
        finding_id=diagnosed.id,
        file=diagnosed.file,
        line_start=ctx.get("line_start"),
        line_end=ctx.get("line_end"),
        wcag_criterion=diagnosed.wcag_criterion,
        root_cause=diagnosed.root_cause,
        affected_element=diagnosed.affected_element,
        user_impact=diagnosed.user_impact,
        fix_strategy=diagnosed.fix_strategy,
        grounding_sources=list(diagnosed.grounding_sources or []),
    )


def classify_verification_failure(
    vr: VerificationResult,
) -> Tuple[Optional[FailureCategory], List[str], List[str], List[str]]:
    """Map a VerificationResult into a structured FailureCategory and check lists."""
    passed: List[str] = []
    failed: List[str] = []
    skipped: List[str] = []

    reason = (vr.reason or "").lower()
    if vr.verified:
        passed.append("axe-core")
        if vr.tests_passed is True:
            passed.append("regression-tests")
        elif vr.tests_passed is None:
            skipped.append("regression-tests")
        return None, passed, failed, skipped

    if "sandbox unavailable" in reason:
        skipped.extend(["axe-core", "regression-tests"])
        return FailureCategory.SANDBOX_UNAVAILABLE, passed, failed, skipped

    if "patch location mismatch" in reason or "fix_application_failed" in reason:
        failed.append("patch-apply")
        skipped.extend(["axe-core", "regression-tests"])
        return FailureCategory.PATCH_APPLY_FAILED, passed, failed, skipped

    if vr.tests_passed is False or "regression_tests_failed" in reason:
        passed.append("axe-core") if not vr.violation_still_present else failed.append("axe-core")
        failed.append("regression-tests")
        return FailureCategory.TEST_SUITE_FAILED, passed, failed, skipped

    if "accessibility_score_regressed" in reason:
        failed.append("axe-core")
        return FailureCategory.NEW_REGRESSION_INTRODUCED, passed, failed, skipped

    if vr.violation_still_present or "violation_still_present" in reason:
        failed.append("axe-core")
        if vr.tests_passed is True:
            passed.append("regression-tests")
        elif vr.tests_passed is None:
            skipped.append("regression-tests")
        return FailureCategory.TARGET_VIOLATION_PERSISTS, passed, failed, skipped

    failed.append("axe-core")
    return FailureCategory.SYNTAX_OR_BUILD_ERROR, passed, failed, skipped


async def _sync_usage_to_db(scan_id: str) -> None:
    """Persist current per-scan LLM token usage & cost to durable storage."""
    usage = get_scan_usage_stats(scan_id)
    if usage.get("total_calls", 0) > 0 or usage.get("total_cost_usd", 0.0) > 0:
        await update_scan_fields(
            scan_id,
            ultra_calls_used=usage.get("ultra_calls", 0),
            ultra_cost_usd=usage.get("ultra_cost_usd", 0.0),
            fast_cost_usd=usage.get("fast_cost_usd", 0.0),
        )


async def _hydrate_memory_state_from_db(scan_id: str) -> Optional[Dict[str, Any]]:
    """Rehydrate in-memory `scans[scan_id]` from durable DB state after a worker restart."""
    row = await get_scan_row(scan_id)
    if row is None:
        return None

    violations: List[DiagnosedViolation] = []
    for f in sorted(row.findings, key=lambda x: (x.priority_rank or 9999)):
        brief = f.repair_brief or {}
        raw_cat = f.category
        if isinstance(raw_cat, str) and "." in raw_cat:
            raw_cat = raw_cat.split(".")[-1]
        try:
            cat_val = ViolationCategory(raw_cat)
        except Exception:
            cat_val = ViolationCategory.OTHER
        violations.append(
            DiagnosedViolation(
                id=f.violation_id,
                file=f.file,
                line=f.line,
                type=f.rule_id,
                severity=f.severity,
                description=f.description,
                selector=f.selector,
                context_snippet=f.context_snippet,
                wcag_criterion=f.wcag_criterion,
                category=cat_val,
                severity_score=f.severity_score,
                priority_rank=f.priority_rank,
                root_cause=brief.get("root_cause", "Accessibility defect."),
                affected_element=brief.get("affected_element", f.selector or "element"),
                user_impact=brief.get("user_impact", "Impacts assistive technology users."),
                fix_strategy=brief.get("fix_strategy", "Remediate per WCAG 2.2."),
                plain_explanation=f.plain_explanation or "",
            )
        )

    # Pick the latest attempt per violation_id as active fix
    latest_attempts: Dict[str, Any] = {}
    for att in sorted(row.patch_attempts, key=lambda a: a.attempt_number):
        latest_attempts[att.violation_id] = att

    fixes: List[ProposedFix] = []
    verifications: List[VerificationResult] = []
    for v_id, att in latest_attempts.items():
        fixes.append(
            ProposedFix(
                fix_id=f"fix_{v_id}",
                violation_id=v_id,
                file=att.file,
                line_start=att.line_start,
                line_end=att.line_end,
                original_lines=att.original_lines,
                fixed_lines=att.fixed_lines,
                diff=att.diff,
                explanation_of_change=att.explanation,
                status=att.status,
                failure_reason=att.failure_reason,
            )
        )
        if att.verification is not None:
            vr = att.verification
            verifications.append(
                VerificationResult(
                    fix_id=vr.fix_id,
                    violation_id=vr.violation_id,
                    axe_score_before=vr.axe_score_before,
                    axe_score_after=vr.axe_score_after,
                    violation_still_present=not vr.target_resolved,
                    tests_passed=vr.tests_passed,
                    test_status=vr.test_status,
                    verified=vr.verified,
                    reason=vr.reason,
                    violations_resolved=vr.target_resolved,
                    sandbox_id=vr.sandbox_id,
                )
            )

    scans[scan_id] = {
        "scan_id": row.scan_id,
        "repo_url": row.repo_url,
        "branch": row.branch,
        "source_commit_sha": row.source_commit_sha,
        "repo_path": row.repo_path,
        "files": row.scannable_files or [],
        "file_count": len(row.scannable_files or []),
        "scan_batch": row.scan_batch or [],
        "batch_count": len(row.scan_batch or []),
        "violations": violations,
        "diagnosed_violations": violations,
        "fixes": fixes,
        "verification_results": verifications,
        "overall_score_before": row.baseline_score,
        "baseline_axe_violations": row.baseline_violations or [],
        "overall_score_after": row.overall_score_after,
        "executive_summary": row.executive_summary,
        "status": row.status,
        "current_stage": row.current_stage,
        "is_active_real_scan": True,
        "revisions_used": row.revisions_used,
        "start_timestamp": row.created_at.timestamp() if row.created_at else None,
        "created_at": row.created_at,
    }
    if (row.fast_cost_usd or 0.0) > 0 or (row.ultra_cost_usd or 0.0) > 0 or (row.ultra_calls_used or 0) > 0:
        _scan_usage[scan_id] = {
            "scan_id": scan_id,
            "fast_calls": 0,
            "ultra_calls": row.ultra_calls_used or 0,
            "total_calls": max(1, row.ultra_calls_used or 0),
            "fast_cost_usd": row.fast_cost_usd or 0.0,
            "ultra_cost_usd": row.ultra_cost_usd or 0.0,
            "total_cost_usd": round((row.fast_cost_usd or 0.0) + (row.ultra_cost_usd or 0.0), 6),
            "input_tokens": 0,
            "output_tokens": 0,
        }
    return scans[scan_id]


async def _persist_findings(scan_id: str, violations: List[Violation], repo_path: str) -> None:
    findings_payload: List[Dict[str, Any]] = []
    for v in violations:
        brief_dict: Optional[Dict[str, Any]] = None
        plain_exp = ""
        if isinstance(v, DiagnosedViolation):
            brief_dict = build_repair_brief(v, repo_path).model_dump(mode="json")
            plain_exp = v.plain_explanation or ""
        cat_val = v.category.value if hasattr(v.category, "value") else str(v.category)
        findings_payload.append(
            {
                "violation_id": v.id,
                "file": v.file,
                "line": v.line,
                "rule_id": v.type,
                "wcag_criterion": v.wcag_criterion,
                "severity": v.severity,
                "category": cat_val,
                "description": v.description,
                "context_snippet": v.context_snippet,
                "selector": v.selector,
                "severity_score": v.severity_score,
                "priority_rank": v.priority_rank,
                "repair_brief": brief_dict,
                "plain_explanation": plain_exp,
            }
        )
    if findings_payload:
        await save_findings(scan_id, findings_payload)


async def run_orchestrated_scan(scan_id: str) -> None:
    """Execute or resume a scan through Detect -> Diagnose -> Repair -> Verify -> Review."""
    scan_row = await get_scan_row(scan_id)
    if scan_row is None:
        # Ensure DB row exists if started via legacy in-memory path
        mem = get_scan(scan_id)
        if not mem:
            raise ValueError(f"Scan '{scan_id}' not found.")
        scan_row = await create_or_update_scan(
            scan_id=scan_id,
            repo_url=mem.get("repo_url", ""),
            branch=mem.get("branch", "main"),
            source_commit_sha=mem.get("source_commit_sha"),
            repo_path=mem.get("repo_path"),
            status=mem.get("status", "prepared"),
            scannable_files=mem.get("files", []),
            scan_batch=mem.get("scan_batch", []),
        )
    elif scan_id not in scans or not scans[scan_id].get("is_active_real_scan"):
        await _hydrate_memory_state_from_db(scan_id)

    scan_data = get_scan(scan_id)
    repo_path = scan_data.get("repo_path", "") or (scan_row.repo_path or "")
    commit_sha = scan_data.get("source_commit_sha") or scan_row.source_commit_sha
    completed = set(scan_row.completed_stages or [])

    from app.routers.websocket import broadcast_progress

    # 1. DETECT
    if "detect" not in completed:
        await broadcast_progress(
            scan_id=scan_id,
            stage="scanning",
            progress=15,
            message="Detecting accessibility violations across repository chunks...",
        )
        violations = await detect_violations(scan_id)
        await _persist_findings(scan_id, violations, repo_path)
        await _sync_usage_to_db(scan_id)
        await mark_stage_completed(scan_id, "detect", next_stage="diagnose")
    else:
        logger.info(f"[{scan_id}] Skipping completed stage 'detect'")

    # 2. DIAGNOSE + EXPLAIN
    if "diagnose" not in completed:
        await broadcast_progress(
            scan_id=scan_id,
            stage="diagnosing",
            progress=45,
            message="Diagnosing root causes and building repair briefs...",
        )
        await diagnose_all(scan_id)
        explained = await generate_all_explanations(scan_id)
        await _persist_findings(scan_id, explained, repo_path)
        await _sync_usage_to_db(scan_id)
        await mark_stage_completed(scan_id, "diagnose", next_stage="repair")
    else:
        logger.info(f"[{scan_id}] Skipping completed stage 'diagnose'")

    # 3. REPAIR (Attempt 1)
    if "repair" not in completed:
        await broadcast_progress(
            scan_id=scan_id,
            stage="fixing",
            progress=65,
            message="Synthesizing scoped remediation patches...",
        )
        fixes = await generate_all_fixes(scan_id)
        scan_data["fixes"] = fixes
        for fx in fixes:
            await save_patch_attempt(
                scan_id=scan_id,
                violation_id=fx.violation_id,
                attempt_number=1,
                source_commit_sha=commit_sha,
                file=fx.file,
                line_start=fx.line_start,
                line_end=fx.line_end,
                original_lines=fx.original_lines,
                fixed_lines=fx.fixed_lines,
                diff=fx.diff,
                explanation=fx.explanation_of_change or fx.explanation or "",
                status=fx.status,
                failure_reason=fx.failure_reason,
            )
        await _sync_usage_to_db(scan_id)
        await mark_stage_completed(scan_id, "repair", next_stage="verify")
    else:
        logger.info(f"[{scan_id}] Skipping completed stage 'repair'")

    # 4. VERIFY + BOUNDED REPAIR LOOP
    if "verify" not in completed:
        try:
            baseline_score = await get_baseline_score(scan_id, repo_path)
            if baseline_score is not None:
                await update_scan_fields(
                    scan_id,
                    baseline_score=baseline_score,
                    baseline_violations=scan_data.get("baseline_axe_violations", []),
                )

            fixes_list: List[ProposedFix] = list(scan_data.get("fixes", []))
            eligible_fixes = [f for f in fixes_list if getattr(f, "status", "proposed") != "failed"]
            if baseline_score is None:
                v_results = await verify_all_fixes(scan_id)
            else:
                max_workers = max(1, settings.SANDBOX_MAX_CONCURRENT - 1)
                verif_sem = asyncio.Semaphore(max_workers)

                async def _verify_one(fx: ProposedFix) -> VerificationResult:
                    async with verif_sem:
                        return await verify_single_fix(
                            fix=fx,
                            repo_path=repo_path,
                            scan_id=scan_id,
                            base_score=baseline_score,
                        )

                v_results = list(await asyncio.gather(*[_verify_one(fx) for fx in eligible_fixes]))
                scan_data["verification_results"] = v_results
            vr_by_fix = {vr.fix_id: vr for vr in v_results}
            diagnosed_map: Dict[str, DiagnosedViolation] = {
                v.id: v
                for v in (scan_data.get("diagnosed_violations") or scan_data.get("violations", []))
                if isinstance(v, DiagnosedViolation)
            }

            revisions_used = scan_row.revisions_used or 0
            max_scan_revs = getattr(settings, "MAX_REVISIONS_PER_SCAN", 5)
            max_finding_revs = getattr(settings, "MAX_REVISIONS_PER_FINDING", 1)

            for idx, fx in enumerate(fixes_list):
                vr = vr_by_fix.get(fx.fix_id)
                if vr is None:
                    continue

                f_cat, c_pass, c_fail, c_skip = classify_verification_failure(vr)
                att1_id = f"{scan_id}:{fx.violation_id}:att_1"
                await save_verification_result(
                    scan_id=scan_id,
                    patch_attempt_id=att1_id,
                    fix_id=fx.fix_id,
                    violation_id=fx.violation_id,
                    sandbox_id=vr.sandbox_id,
                    axe_score_before=vr.axe_score_before,
                    axe_score_after=vr.axe_score_after,
                    target_resolved=bool(vr.violations_resolved),
                    new_regressions=[],
                    checks_passed=c_pass,
                    checks_failed=c_fail,
                    checks_skipped=c_skip,
                    test_status=vr.test_status,
                    tests_passed=vr.tests_passed,
                    verified=vr.verified,
                    failure_category=f_cat.value if f_cat else None,
                    reason=vr.reason,
                )
                if f_cat is not None:
                    await save_patch_attempt(
                        scan_id=scan_id,
                        violation_id=fx.violation_id,
                        attempt_number=1,
                        source_commit_sha=commit_sha,
                        file=fx.file,
                        line_start=fx.line_start,
                        line_end=fx.line_end,
                        original_lines=fx.original_lines,
                        fixed_lines=fx.fixed_lines,
                        diff=fx.diff,
                        explanation=fx.explanation_of_change or fx.explanation or "",
                        status="failed",
                        failure_category=f_cat.value,
                        failure_reason=vr.reason,
                    )

                # Bounded Revision: Attempt 2 if Attempt 1 failed with actionable category
                if (
                    not vr.verified
                    and f_cat is not None
                    and f_cat != FailureCategory.SANDBOX_UNAVAILABLE
                    and max_finding_revs >= 1
                    and revisions_used < max_scan_revs
                    and fx.violation_id in diagnosed_map
                ):
                    revisions_used += 1
                    diag_v = diagnosed_map[fx.violation_id]
                    logger.info(
                        f"[{scan_id}] Triggering bounded revision (attempt 2) for {fx.violation_id} "
                        f"after {f_cat.value}: {vr.reason}"
                    )
                    revised_fix = await generate_fix(
                        diagnosed=diag_v,
                        repo_path=repo_path,
                        scan_id=scan_id,
                        previous_attempt=fx,
                        failure_category=f_cat.value,
                        failure_reason_feedback=vr.reason,
                    )
                    att2_id = f"{scan_id}:{fx.violation_id}:att_2"
                    await save_patch_attempt(
                        scan_id=scan_id,
                        violation_id=fx.violation_id,
                        attempt_number=2,
                        source_commit_sha=commit_sha,
                        file=revised_fix.file,
                        line_start=revised_fix.line_start,
                        line_end=revised_fix.line_end,
                        original_lines=revised_fix.original_lines,
                        fixed_lines=revised_fix.fixed_lines,
                        diff=revised_fix.diff,
                        explanation=revised_fix.explanation_of_change or "",
                        status=revised_fix.status,
                        failure_reason=revised_fix.failure_reason,
                    )

                    if revised_fix.status != "failed":
                        vr2 = await verify_single_fix(
                            fix=revised_fix,
                            repo_path=repo_path,
                            scan_id=scan_id,
                            base_score=baseline_score,
                        )
                        f_cat2, c_pass2, c_fail2, c_skip2 = classify_verification_failure(vr2)
                        await save_verification_result(
                            scan_id=scan_id,
                            patch_attempt_id=att2_id,
                            fix_id=revised_fix.fix_id,
                            violation_id=revised_fix.violation_id,
                            sandbox_id=vr2.sandbox_id,
                            axe_score_before=vr2.axe_score_before,
                            axe_score_after=vr2.axe_score_after,
                            target_resolved=bool(vr2.violations_resolved),
                            new_regressions=[],
                            checks_passed=c_pass2,
                            checks_failed=c_fail2,
                            checks_skipped=c_skip2,
                            test_status=vr2.test_status,
                            tests_passed=vr2.tests_passed,
                            verified=vr2.verified,
                            failure_category=f_cat2.value if f_cat2 else None,
                            reason=vr2.reason,
                        )
                        if vr2.verified:
                            fixes_list[idx] = revised_fix
                            vr_by_fix[revised_fix.fix_id] = vr2

            scan_data["fixes"] = fixes_list
            scan_data["verification_results"] = list(vr_by_fix.values())
            await update_scan_fields(scan_id, revisions_used=revisions_used)
            await calculate_overall_improvement(scan_id)
        except Exception as verify_err:
            logger.warning(f"Verification stage encountered an error for scan {scan_id}: {verify_err}")
        finally:
            await cleanup_scan_sandboxes(scan_id)
        await mark_stage_completed(scan_id, "verify", next_stage="review")
    else:
        logger.info(f"[{scan_id}] Skipping completed stage 'verify'")

    # 5. REVIEW (Report Consolidation & Persistence)
    if "review" not in completed:
        final_report = build_scan_report(scan_id)
        exec_summary = await generate_executive_summary(final_report)
        final_report.executive_summary = exec_summary

        stats = final_report.summary or {}
        verified_count = stats.get("fixed_and_verified", 0)
        total_violations = stats.get("total_violations", len(final_report.violations))
        update_scan(
            scan_id=scan_id,
            report=final_report,
            executive_summary=exec_summary,
            verified_count=verified_count,
        )
        try:
            save_report_files(final_report, scan_id, executive_summary=exec_summary)
        except Exception as save_err:
            logger.warning(f"Could not persist report files: {save_err}")

        usage = get_scan_usage_stats(scan_id)
        await update_scan_fields(
            scan_id,
            overall_score_after=final_report.overall_score_after,
            executive_summary=exec_summary,
            ultra_calls_used=usage.get("ultra_calls", 0),
            ultra_cost_usd=usage.get("ultra_cost_usd", 0.0),
            fast_cost_usd=usage.get("fast_cost_usd", 0.0),
        )
        await mark_stage_completed(scan_id, "review", next_stage="completed", status="completed")

        await broadcast_progress(
            scan_id=scan_id,
            stage="completed",
            progress=100,
            message=f"Scan complete — {verified_count} of {total_violations} violations fixed and verified",
            data={
                "fixed_and_verified": verified_count,
                "total_violations": total_violations,
                "score_before": final_report.overall_score_before,
                "score_after": final_report.overall_score_after,
                "executive_summary": exec_summary,
            },
        )
    else:
        logger.info(f"[{scan_id}] Skipping completed stage 'review'")
