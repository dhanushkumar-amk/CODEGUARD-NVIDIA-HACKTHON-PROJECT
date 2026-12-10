"""
Report Router: Endpoints to retrieve full accessibility audit and verification reports.
"""
import asyncio
from datetime import datetime, timezone
import hashlib
import logging
from typing import Any, Dict, List, Optional, Tuple
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.db.repository import get_scan_row, save_bundle_approval
from app.models.schemas import (
    AttemptHistoryItem,
    BundleApproveRequest,
    BundleApproveResponse,
    BundleVerifyRequest,
    BundleVerifyResponse,
    ProposedFix,
    ScanReport,
)
from app.services.aggregator_service import build_scan_report
from app.services.evidence_view_service import (
    EvidencePlannerBusy,
    EvidencePlannerUnavailable,
    EvidenceView,
    EvidenceViewRequest,
    plan_evidence_view,
)
from app.state import get_scan, scans

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Reports"])


class CreatePRRequest(BaseModel):
    repo_url: Optional[str] = None
    bundle_hash: Optional[str] = None
    source_commit_sha: Optional[str] = None


def _compute_bundle_hash(
    source_commit_sha: Optional[str],
    attempt_ids: List[str],
    diffs: List[str],
) -> str:
    payload = f"{source_commit_sha or ''}|{'|'.join(sorted(attempt_ids))}|{'|'.join(diffs)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@router.get(
    "/{scan_id}",
    response_model=ScanReport,
    summary="Get complete audit report and compliance score",
)
async def get_scan_report(scan_id: str) -> ScanReport:
    """
    Retrieve comprehensive report containing before/after compliance scores,
    all identified violations, synthesized patches, and sandbox test results.
    Returns the real aggregated report from build_scan_report().
    """
    # Hydrate durable DB state first if this scan isn't actively loaded in memory
    scan_row = None
    try:
        scan_row = await get_scan_row(scan_id)
        if scan_row is not None and (scan_id not in scans or not scans[scan_id].get("is_active_real_scan")):
            from app.services.orchestrator import _hydrate_memory_state_from_db
            await _hydrate_memory_state_from_db(scan_id)
    except Exception as db_err:
        logger.warning(f"Skipping DB hydration for report {scan_id}: {db_err}")

    scan = get_scan(scan_id)
    if not scan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Scan report not found for scan_id: {scan_id}",
        )

    # Return cached report if available, otherwise dynamically build it
    report = scan.get("report")
    if not report or getattr(report, "summary", None) is None:
        try:
            report = build_scan_report(scan_id)
        except Exception as exc:
            # If report is already present, fallback
            if not report:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Error compiling scan report: {str(exc)}",
                )

    # Enrich with durable DB source_commit_sha & attempt_history if available
    try:
        if scan_row is None:
            scan_row = await get_scan_row(scan_id)
        if scan_row is not None:
            if scan_row.source_commit_sha and not report.source_commit_sha:
                report.source_commit_sha = scan_row.source_commit_sha
            history: Dict[str, List[AttemptHistoryItem]] = {}
            for att in sorted(scan_row.patch_attempts, key=lambda a: a.attempt_number):
                verif = att.verification
                item = AttemptHistoryItem(
                    attempt_id=att.id,
                    violation_id=att.violation_id,
                    attempt_number=att.attempt_number,
                    source_commit_sha=att.source_commit_sha,
                    file=att.file,
                    diff=att.diff,
                    explanation=att.explanation,
                    status=att.status,
                    failure_category=att.failure_category,
                    failure_reason=att.failure_reason,
                    verified=verif.verified if verif else None,
                    axe_score_before=verif.axe_score_before if verif else None,
                    axe_score_after=verif.axe_score_after if verif else None,
                    checks_passed=list(verif.checks_passed or []) if verif else [],
                    checks_failed=list(verif.checks_failed or []) if verif else [],
                    checks_skipped=list(verif.checks_skipped or []) if verif else [],
                )
                history.setdefault(att.violation_id, []).append(item)
            if history:
                report.attempt_history = history
    except Exception as db_err:
        logger.debug(f"Skipping DB enrichment for report {scan_id}: {db_err}")

    return report


@router.post("/{scan_id}/evidence-view", response_model=EvidenceView)
async def create_evidence_view(scan_id: str, request: EvidenceViewRequest) -> EvidenceView:
    report = await get_scan_report(scan_id)
    try:
        return await plan_evidence_view(report, request.question)
    except EvidencePlannerBusy:
        raise HTTPException(status_code=429, detail="Evidence planner is busy. Try again shortly.")
    except EvidencePlannerUnavailable:
        raise HTTPException(status_code=503, detail="Could not compose an evidence view.")


@router.get(
    "/{scan_id}/markdown",
    summary="Get complete report as formatted raw Markdown",
)
async def get_scan_report_markdown(scan_id: str):
    """Returns the comprehensive audit report as clean, formatted Markdown."""
    from fastapi.responses import PlainTextResponse
    from app.services.report_formatter_service import (
        format_report_as_markdown,
        generate_executive_summary,
    )

    report = await get_scan_report(scan_id)
    summary = report.executive_summary or await generate_executive_summary(report)
    md_content = format_report_as_markdown(report, summary)
    return PlainTextResponse(content=md_content, media_type="text/plain; charset=utf-8")


@router.get(
    "/{scan_id}/html",
    summary="Get complete report as formatted HTML document",
)
async def get_scan_report_html(scan_id: str):
    """Returns the comprehensive audit report as a styled standalone HTML document."""
    from fastapi.responses import HTMLResponse
    from app.services.report_formatter_service import (
        format_report_as_html,
        generate_executive_summary,
    )

    report = await get_scan_report(scan_id)
    summary = report.executive_summary or await generate_executive_summary(report)
    html_content = format_report_as_html(report, summary)
    return HTMLResponse(content=html_content, media_type="text/html; charset=utf-8")


@router.get(
    "/{scan_id}/download",
    summary="Download complete audit report as standalone HTML file",
)
async def download_scan_report(scan_id: str):
    """Offers the standalone HTML audit report as a downloadable file attachment."""
    from fastapi.responses import Response
    from app.services.report_formatter_service import (
        format_report_as_html,
        generate_executive_summary,
        save_report_files,
    )

    report = await get_scan_report(scan_id)
    summary = report.executive_summary or await generate_executive_summary(report)
    html_content = format_report_as_html(report, summary)

    # Also persist to disk
    try:
        save_report_files(report, scan_id, executive_summary=summary)
    except Exception as save_err:
        logger.warning(f"Could not persist report files to disk: {save_err}")

    filename = f"codeguard-report-{scan_id}.html"
    return Response(
        content=html_content,
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _resolve_bundle_fixes(
    scan: Dict[str, Any],
    scan_row: Any,
    attempt_ids: List[str],
) -> List[Tuple[ProposedFix, Optional[Any]]]:
    """Resolve selected attempt_ids (or fix_ids) into (ProposedFix, Violation) pairs."""
    viol_map = {v.id: v for v in scan.get("violations", [])}
    selected: List[Tuple[ProposedFix, Optional[Any]]] = []

    if scan_row is not None and scan_row.patch_attempts:
        att_by_id = {a.id: a for a in scan_row.patch_attempts}
        for aid in attempt_ids:
            att = att_by_id.get(aid)
            if att:
                fx = ProposedFix(
                    fix_id=f"fix_{att.violation_id}",
                    violation_id=att.violation_id,
                    file=att.file,
                    line_start=att.line_start,
                    line_end=att.line_end,
                    original_lines=att.original_lines,
                    fixed_lines=att.fixed_lines,
                    diff=att.diff,
                    explanation_of_change=att.explanation,
                    status=att.status,
                )
                selected.append((fx, viol_map.get(att.violation_id)))

    if not selected:
        fix_by_id = {f.fix_id: f for f in scan.get("fixes", [])}
        for aid in attempt_ids:
            fx = fix_by_id.get(aid)
            if fx:
                selected.append((fx, viol_map.get(fx.violation_id)))

    return selected


@router.post(
    "/{scan_id}/verify-bundle",
    response_model=BundleVerifyResponse,
    summary="Verify a selected bundle of patches together in a fresh sandbox",
)
async def verify_bundle_endpoint(scan_id: str, payload: BundleVerifyRequest) -> BundleVerifyResponse:
    """Applies all selected patches together in a fresh sandbox to detect merge/a11y conflicts."""
    if not payload.attempt_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Select at least one patch attempt to verify.",
        )

    scan = get_scan(scan_id)
    scan_row = await get_scan_row(scan_id)
    commit_sha = (scan_row.source_commit_sha if scan_row else None) or (scan.get("source_commit_sha") if scan else None)
    repo_path = (scan_row.repo_path if scan_row else None) or (scan.get("repo_path") if scan else None)

    selected = _resolve_bundle_fixes(scan or {}, scan_row, payload.attempt_ids)
    if not selected:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="None of the requested patch attempts were found for this scan.",
        )

    bundle_hash = _compute_bundle_hash(
        source_commit_sha=commit_sha,
        attempt_ids=payload.attempt_ids,
        diffs=[fx.diff for fx, _ in selected],
    )

    conflicts: List[str] = []
    axe_score_after: Optional[float] = None
    bundle_verified = False
    err_msg: Optional[str] = None

    if not repo_path:
        err_msg = "Repository workspace path unavailable for combined bundle verification."
        conflicts.append(err_msg)
    else:
        from app.services.axe_runner_service import run_axe_check
        from app.services.fix_applier_service import apply_fix_to_file, read_file_from_sandbox
        from app.services.sandbox_client import destroy_sandbox, upload_files
        from app.services.sandbox_orchestrator import install_dependencies, prepare_verification_sandbox
        from app.services.test_runner_service import run_test_suite

        sb_id: Optional[str] = None
        try:
            sb_id = await prepare_verification_sandbox(
                repo_path=repo_path,
                scan_id=scan_id,
                fix_id=f"bundle_{bundle_hash[:8]}",
            )
            await install_dependencies(sandbox_id=sb_id, repo_path=repo_path, scan_id=scan_id)

            for fx, _ in selected:
                try:
                    content = await read_file_from_sandbox(sb_id, fx.file)
                    patched = apply_fix_to_file(content, fx)
                    await upload_files(sb_id, {fx.file: patched})
                except Exception as apply_err:
                    conflicts.append(f"{fx.fix_id} ({fx.file}): {apply_err}")

            if not conflicts:
                axe_res = await run_axe_check(sandbox_id=sb_id, timeout=60, scan_id=scan_id)
                if axe_res.get("score") is None:
                    conflicts.append(f"axe-core failed: {axe_res.get('error', 'unknown error')}")
                else:
                    axe_score_after = float(axe_res["score"])
                    baseline = (scan_row.baseline_score if scan_row else None) or (scan.get("overall_score_before") if scan else None)
                    if baseline is not None and axe_score_after < float(baseline):
                        conflicts.append(
                            f"Bundle regressed accessibility score ({baseline}% -> {axe_score_after}%)."
                        )

                test_res = await run_test_suite(sandbox_id=sb_id, repo_path=repo_path, timeout=60)
                if test_res.status == "failed":
                    conflicts.append("Project regression test suite failed for combined bundle.")

            bundle_verified = len(conflicts) == 0
            if conflicts:
                err_msg = "; ".join(conflicts)
        except Exception as exc:
            err_msg = f"Bundle verification error: {exc}"
            conflicts.append(err_msg)
        finally:
            if sb_id:
                try:
                    await destroy_sandbox(sb_id)
                except Exception:
                    pass

    await save_bundle_approval(
        scan_id=scan_id,
        bundle_hash=bundle_hash,
        source_commit_sha=commit_sha,
        selected_attempt_ids=payload.attempt_ids,
        bundle_verified=bundle_verified,
        bundle_verification_error=err_msg,
    )

    return BundleVerifyResponse(
        scan_id=scan_id,
        bundle_hash=bundle_hash,
        source_commit_sha=commit_sha,
        bundle_verified=bundle_verified,
        axe_score_after=axe_score_after,
        conflicts=conflicts,
        error=err_msg,
    )


@router.post(
    "/{scan_id}/approve-bundle",
    response_model=BundleApproveResponse,
    summary="Explicitly approve a verified patch bundle for a pinned source commit",
)
async def approve_bundle_endpoint(scan_id: str, payload: BundleApproveRequest) -> BundleApproveResponse:
    """Lock human approval to the exact verified bundle_hash and source_commit_sha."""
    if not payload.confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation (confirmed=true) is required.",
        )

    scan_row = await get_scan_row(scan_id)
    if scan_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Scan '{scan_id}' not found.")

    matching = next(
        (b for b in scan_row.bundle_approvals if b.bundle_hash == payload.bundle_hash),
        None,
    )
    if matching is None or not matching.bundle_verified:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bundle has not passed combined sandbox verification. Verify the bundle first.",
        )

    expected_sha = scan_row.source_commit_sha
    if expected_sha and payload.source_commit_sha != expected_sha:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Source commit mismatch (expected '{expected_sha}', got '{payload.source_commit_sha}'). Re-verify and approve.",
        )

    now = datetime.now(timezone.utc)
    await save_bundle_approval(
        scan_id=scan_id,
        bundle_hash=matching.bundle_hash,
        source_commit_sha=expected_sha,
        selected_attempt_ids=matching.selected_attempt_ids,
        bundle_verified=True,
        approved_by=payload.approved_by or "reviewer",
        approved_at=now,
    )

    return BundleApproveResponse(
        scan_id=scan_id,
        bundle_hash=matching.bundle_hash,
        source_commit_sha=expected_sha,
        approved=True,
        approved_at=now,
    )


@router.post(
    "/{scan_id}/create-pr",
    summary="Create a remediation branch and open a draft GitHub pull request for an approved bundle",
)
async def create_pr_endpoint(scan_id: str, payload: Optional[CreatePRRequest] = None) -> Dict[str, Any]:
    """
    Opens a draft GitHub pull request idempotently.
    When bundle_hash is supplied (or bundle approvals exist), enforces verification + explicit approval
    matching the pinned source_commit_sha and returns any existing PR on repeated submissions.
    """
    scan = get_scan(scan_id)
    scan_row = await get_scan_row(scan_id)

    repo_url = None
    if payload and payload.repo_url:
        repo_url = payload.repo_url
    elif scan_row and scan_row.repo_url:
        repo_url = scan_row.repo_url
    elif scan and scan.get("repo_url"):
        repo_url = scan.get("repo_url")

    if not repo_url:
        return {
            "status": "failed",
            "error": f"No repository URL found for scan '{scan_id}'.",
        }

    selected_fixes: Optional[List[Tuple[ProposedFix, Optional[Any]]]] = None
    approved_row = None

    if payload and payload.bundle_hash:
        if scan_row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Scan '{scan_id}' not found.")
        approved_row = next(
            (b for b in scan_row.bundle_approvals if b.bundle_hash == payload.bundle_hash),
            None,
        )
        if approved_row is None or not approved_row.bundle_verified or approved_row.approved_at is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Bundle must be verified and explicitly approved before opening a draft PR.",
            )
        if scan_row.source_commit_sha and payload.source_commit_sha != scan_row.source_commit_sha:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Source commit SHA changed since approval. Re-verify and approve.",
            )
        if approved_row.pr_url:
            return {
                "status": "success",
                "pr_url": approved_row.pr_url,
                "files_changed": len(approved_row.selected_attempt_ids or []),
                "draft": True,
                "idempotent": True,
            }
        selected_fixes = _resolve_bundle_fixes(scan or {}, scan_row, approved_row.selected_attempt_ids or [])

    from app.services.github_service import create_remediation_pr

    if selected_fixes is not None:
        result = await asyncio.to_thread(
            create_remediation_pr,
            repo_url=repo_url,
            scan_id=scan_id,
            draft=True,
            selected_fixes=selected_fixes,
        )
    else:
        result = await asyncio.to_thread(
            create_remediation_pr,
            repo_url=repo_url,
            scan_id=scan_id,
        )

    if approved_row is not None and result.get("status") == "success" and result.get("pr_url"):
        await save_bundle_approval(
            scan_id=scan_id,
            bundle_hash=approved_row.bundle_hash,
            source_commit_sha=approved_row.source_commit_sha,
            selected_attempt_ids=approved_row.selected_attempt_ids,
            bundle_verified=True,
            approved_by=approved_row.approved_by,
            approved_at=approved_row.approved_at,
            pr_url=result["pr_url"],
        )

    return result
