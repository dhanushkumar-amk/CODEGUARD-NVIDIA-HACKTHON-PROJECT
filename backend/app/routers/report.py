"""
Report Router: Endpoints to retrieve full accessibility audit and verification reports.
"""
import asyncio
import logging
from typing import Any, Dict, Optional
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.models.schemas import ScanReport
from app.services.aggregator_service import build_scan_report
from app.services.evidence_view_service import (
    EvidencePlannerBusy,
    EvidencePlannerUnavailable,
    EvidenceView,
    EvidenceViewRequest,
    plan_evidence_view,
)
from app.state import get_scan

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Reports"])


class CreatePRRequest(BaseModel):
    repo_url: Optional[str] = None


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


@router.post(
    "/{scan_id}/create-pr",
    summary="Create a remediation branch and open a real GitHub pull request with verified fixes",
)
async def create_pr_endpoint(scan_id: str, payload: Optional[CreatePRRequest] = None) -> Dict[str, Any]:
    """
    Creates a dedicated GitHub remediation branch off the default/base branch,
    commits all verified accessibility fixes, and opens a real pull request.
    Returns:
        {"pr_url": str, "files_changed": int, "status": "success"} or
        {"status": "failed", "error": <clear message>}
    """
    scan = get_scan(scan_id)
    repo_url = None
    if payload and payload.repo_url:
        repo_url = payload.repo_url
    elif scan and scan.get("repo_url"):
        repo_url = scan.get("repo_url")

    if not repo_url:
        return {
            "status": "failed",
            "error": f"No repository URL found for scan '{scan_id}'.",
        }

    from app.services.github_service import create_remediation_pr

    result = await asyncio.to_thread(create_remediation_pr, repo_url=repo_url, scan_id=scan_id)
    return result
