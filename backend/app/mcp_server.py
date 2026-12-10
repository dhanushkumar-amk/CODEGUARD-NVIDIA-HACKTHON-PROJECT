"""Read-only Python MCP server exposing CodeGuard audit findings and verification evidence.

Backed by the exact same SQLAlchemy persistence layer and FastAPI report services
used by the React dashboard. Exposes strictly read-only tools; approvals and
draft PR creation stay exclusively inside the web application.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional, Tuple

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from app.db.models import FindingRow, PatchAttemptRow, ScanRow, VerificationResultRow
from app.db.repository import get_scan_row
from app.models.schemas import ScanReport
from app.routers.report import get_scan_report

_SCAN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,64}$")
_READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

_STATUS_ALIASES: Dict[str, str] = {
    "verified": "fixed_and_verified",
    "passed": "fixed_and_verified",
    "failed": "fix_failed",
    "unverified": "fixed_not_verified",
}


def _normalize_finding_id(scan_id: str, finding_id: str) -> str:
    """Normalize either 'viol_01' or '<scan_id>:viol_01' to bare violation_id."""
    prefix = f"{scan_id}:"
    clean = (finding_id or "").strip()
    if not clean:
        raise ToolError("finding_id must be a non-empty string.")
    if clean.startswith(prefix):
        return clean[len(prefix):]
    return clean


def _validate_scan_access(scan_id: str) -> str:
    """Validate scan_id syntax and optional CODEGUARD_MCP_ALLOWED_SCANS scope."""
    clean_id = (scan_id or "").strip()
    if not _SCAN_ID_RE.match(clean_id):
        raise ToolError(
            "Invalid scan_id format. Expected 3-64 alphanumeric, '-' or '_' characters."
        )

    allowed_raw = os.getenv("CODEGUARD_MCP_ALLOWED_SCANS", "").strip()
    if allowed_raw:
        allowed_ids = {item.strip() for item in allowed_raw.split(",") if item.strip()}
        if clean_id not in allowed_ids:
            raise ToolError(f"Access denied for scan_id '{clean_id}'.")

    return clean_id


async def _load_validated_scan(scan_id: str) -> Tuple[ScanRow, ScanReport]:
    """Validate scan access and return the persisted ScanRow plus ScanReport."""
    clean_id = _validate_scan_access(scan_id)
    scan_row = await get_scan_row(clean_id)
    if scan_row is None:
        raise ToolError(f"Scan not found for scan_id '{clean_id}'.")

    report = await get_scan_report(clean_id)
    return scan_row, report


def _serialize_verification_row(
    verif: Optional[VerificationResultRow],
    attempt: Optional[PatchAttemptRow] = None,
) -> Dict[str, Any]:
    """Serialize structured sandbox verification evidence into a JSON dict."""
    if verif is None:
        return {
            "verified": None,
            "target_resolved": None,
            "axe_score_before": None,
            "axe_score_after": None,
            "new_regressions": [],
            "checks_passed": [],
            "checks_failed": [],
            "checks_skipped": [],
            "test_status": None,
            "tests_passed": None,
            "failure_category": attempt.failure_category if attempt else None,
            "reason": attempt.failure_reason if attempt else None,
        }

    return {
        "sandbox_id": verif.sandbox_id,
        "verified": verif.verified,
        "target_resolved": verif.target_resolved,
        "axe_score_before": verif.axe_score_before,
        "axe_score_after": verif.axe_score_after,
        "new_regressions": list(verif.new_regressions or []),
        "checks_passed": list(verif.checks_passed or []),
        "checks_failed": list(verif.checks_failed or []),
        "checks_skipped": list(verif.checks_skipped or []),
        "test_status": verif.test_status,
        "tests_passed": verif.tests_passed,
        "failure_category": verif.failure_category or (attempt.failure_category if attempt else None),
        "reason": verif.reason or (attempt.failure_reason if attempt else None),
    }


def _matches_status_filter(actual_status: str, requested_status: str) -> bool:
    req = requested_status.strip().lower()
    actual = (actual_status or "").strip().lower()
    canonical = _STATUS_ALIASES.get(req, req)
    return actual == canonical or actual == req


mcp_server = MCPServer(
    name="codeguard-audit-evidence",
    instructions=(
        "Read-only MCP server for inspecting CodeGuard accessibility audit findings, "
        "scoped repair diffs, bounded retry history, and sandbox verification evidence."
    ),
)


@mcp_server.tool(
    name="list_findings",
    description=(
        "List detected WCAG accessibility findings for a scan with RepairBrief metadata "
        "and current verification status, optionally filtered by severity, WCAG rule, or "
        "verification status."
    ),
    annotations=_READ_ONLY_ANNOTATIONS,
)
async def list_findings(
    scan_id: str,
    severity: Optional[str] = None,
    wcag_rule: Optional[str] = None,
    verification_status: Optional[str] = None,
) -> Dict[str, Any]:
    """Return filtered accessibility findings backed by the persisted scan report."""
    scan_row, report = await _load_validated_scan(scan_id)
    findings_by_vid: Dict[str, FindingRow] = {f.violation_id: f for f in scan_row.findings}

    results: List[Dict[str, Any]] = []
    for record in report.unified_records:
        v = record.violation
        db_finding = findings_by_vid.get(v.id)

        if severity and v.severity.strip().lower() != severity.strip().lower():
            continue

        if wcag_rule:
            needle = wcag_rule.strip().lower()
            haystack = " ".join(
                filter(
                    None,
                    [
                        v.type,
                        v.wcag_criterion,
                        db_finding.rule_id if db_finding else None,
                    ],
                )
            ).lower()
            if needle not in haystack:
                continue

        if verification_status and not _matches_status_filter(
            record.final_status, verification_status
        ):
            continue

        repair_brief = db_finding.repair_brief if db_finding and db_finding.repair_brief else {
            "finding_id": v.id,
            "file": v.file,
            "line_start": v.line,
            "line_end": v.line,
            "wcag_criterion": v.wcag_criterion,
            "root_cause": v.root_cause,
            "affected_element": v.affected_element,
            "user_impact": v.user_impact,
            "fix_strategy": v.fix_strategy,
            "grounding_sources": list(v.grounding_sources or []),
        }

        attempts = report.attempt_history.get(v.id, [])
        results.append(
            {
                "finding_id": v.id,
                "file": v.file,
                "line": v.line,
                "rule_id": v.type,
                "wcag_criterion": v.wcag_criterion,
                "severity": v.severity,
                "description": v.description,
                "verification_status": record.final_status,
                "attempt_count": len(attempts),
                "repair_brief": repair_brief,
            }
        )

    return {
        "scan_id": report.scan_id,
        "source_commit_sha": report.source_commit_sha,
        "total_matching": len(results),
        "findings": results,
    }


@mcp_server.tool(
    name="get_patch_diff",
    description=(
        "Return a specific patch attempt's unified diff, pinned source commit SHA, "
        "explanation, and status for a finding in a scan."
    ),
    annotations=_READ_ONLY_ANNOTATIONS,
)
async def get_patch_diff(
    scan_id: str,
    finding_id: str,
    attempt_number: Optional[int] = None,
) -> Dict[str, Any]:
    """Return the requested patch attempt diff and metadata for a scan finding."""
    scan_row, report = await _load_validated_scan(scan_id)
    vid = _normalize_finding_id(report.scan_id, finding_id)

    attempts = sorted(
        report.attempt_history.get(vid, []),
        key=lambda item: item.attempt_number,
    )
    if not attempts:
        # Fallback if a fix exists on unified_records without DB PatchAttemptRows
        matching_record = next(
            (r for r in report.unified_records if r.violation.id == vid and r.fix is not None),
            None,
        )
        if matching_record is None or matching_record.fix is None:
            raise ToolError(
                f"No patch attempts found for finding '{vid}' in scan '{report.scan_id}'."
            )
        if attempt_number is not None and attempt_number != 1:
            raise ToolError(
                f"Attempt {attempt_number} not found for finding '{vid}' in scan '{report.scan_id}'."
            )
        fx = matching_record.fix
        return {
            "scan_id": report.scan_id,
            "finding_id": vid,
            "attempt_id": fx.fix_id,
            "attempt_number": 1,
            "source_commit_sha": report.source_commit_sha,
            "file": fx.file,
            "status": fx.status,
            "diff": fx.diff,
            "explanation": fx.explanation_of_change,
            "failure_category": None,
            "failure_reason": None,
            "verified": matching_record.verification.verified if matching_record.verification else None,
            "available_attempt_numbers": [1],
        }

    available_numbers = [a.attempt_number for a in attempts]
    if attempt_number is not None:
        selected = next((a for a in attempts if a.attempt_number == attempt_number), None)
        if selected is None:
            raise ToolError(
                f"Attempt {attempt_number} not found for finding '{vid}'. "
                f"Available attempts: {available_numbers}."
            )
    else:
        selected = attempts[-1]

    return {
        "scan_id": report.scan_id,
        "finding_id": vid,
        "attempt_id": selected.attempt_id,
        "attempt_number": selected.attempt_number,
        "source_commit_sha": selected.source_commit_sha or report.source_commit_sha,
        "file": selected.file,
        "status": selected.status,
        "diff": selected.diff,
        "explanation": selected.explanation,
        "failure_category": selected.failure_category,
        "failure_reason": selected.failure_reason,
        "verified": selected.verified,
        "available_attempt_numbers": available_numbers,
    }


@mcp_server.tool(
    name="get_verification_evidence",
    description=(
        "Return baseline accessibility results, post-patch axe-core & regression test "
        "checks, regressions introduced, and chronological attempt history for a finding."
    ),
    annotations=_READ_ONLY_ANNOTATIONS,
)
async def get_verification_evidence(
    scan_id: str,
    finding_id: str,
) -> Dict[str, Any]:
    """Return complete sandbox verification evidence and attempt history for a finding."""
    scan_row, report = await _load_validated_scan(scan_id)
    vid = _normalize_finding_id(report.scan_id, finding_id)

    db_finding = next((f for f in scan_row.findings if f.violation_id == vid), None)
    record = next((r for r in report.unified_records if r.violation.id == vid), None)
    if db_finding is None and record is None:
        raise ToolError(
            f"Finding '{vid}' not found in scan '{report.scan_id}'."
        )

    db_attempts = sorted(
        [a for a in scan_row.patch_attempts if a.violation_id == vid],
        key=lambda a: a.attempt_number,
    )
    report_attempts = sorted(
        report.attempt_history.get(vid, []),
        key=lambda a: a.attempt_number,
    )
    report_attempt_by_num = {a.attempt_number: a for a in report_attempts}

    attempt_evidence: List[Dict[str, Any]] = []
    if db_attempts:
        for att in db_attempts:
            verif_dict = _serialize_verification_row(att.verification, att)
            rep_att = report_attempt_by_num.get(att.attempt_number)
            attempt_evidence.append(
                {
                    "attempt_id": att.id,
                    "attempt_number": att.attempt_number,
                    "source_commit_sha": att.source_commit_sha or report.source_commit_sha,
                    "status": att.status,
                    "diff": att.diff,
                    "explanation": att.explanation,
                    **verif_dict,
                    "checks_passed": verif_dict["checks_passed"]
                    or (list(rep_att.checks_passed) if rep_att else []),
                    "checks_failed": verif_dict["checks_failed"]
                    or (list(rep_att.checks_failed) if rep_att else []),
                    "checks_skipped": verif_dict["checks_skipped"]
                    or (list(rep_att.checks_skipped) if rep_att else []),
                }
            )
    elif report_attempts:
        for att in report_attempts:
            attempt_evidence.append(
                {
                    "attempt_id": att.attempt_id,
                    "attempt_number": att.attempt_number,
                    "source_commit_sha": att.source_commit_sha or report.source_commit_sha,
                    "status": att.status,
                    "diff": att.diff,
                    "explanation": att.explanation,
                    "verified": att.verified,
                    "target_resolved": bool(att.verified) if att.verified is not None else None,
                    "axe_score_before": att.axe_score_before,
                    "axe_score_after": att.axe_score_after,
                    "new_regressions": [],
                    "checks_passed": list(att.checks_passed),
                    "checks_failed": list(att.checks_failed),
                    "checks_skipped": list(att.checks_skipped),
                    "test_status": None,
                    "tests_passed": None,
                    "failure_category": att.failure_category,
                    "reason": att.failure_reason,
                }
            )

    latest_post_patch: Optional[Dict[str, Any]] = None
    if attempt_evidence:
        latest = attempt_evidence[-1]
        latest_post_patch = {
            "attempt_number": latest["attempt_number"],
            "verified": latest["verified"],
            "target_resolved": latest["target_resolved"],
            "axe_score_before": latest["axe_score_before"],
            "axe_score_after": latest["axe_score_after"],
            "new_regressions": latest["new_regressions"],
            "checks_passed": latest["checks_passed"],
            "checks_failed": latest["checks_failed"],
            "checks_skipped": latest["checks_skipped"],
            "test_status": latest["test_status"],
            "tests_passed": latest["tests_passed"],
            "failure_category": latest["failure_category"],
            "reason": latest["reason"],
        }
    elif record and record.verification:
        vr = record.verification
        latest_post_patch = {
            "attempt_number": 1,
            "verified": vr.verified,
            "target_resolved": vr.violations_resolved,
            "axe_score_before": vr.axe_score_before,
            "axe_score_after": vr.axe_score_after,
            "new_regressions": [],
            "checks_passed": ["axe-core"] if vr.verified else [],
            "checks_failed": [] if vr.verified else ["axe-core"],
            "checks_skipped": [],
            "test_status": vr.test_status,
            "tests_passed": vr.tests_passed,
            "failure_category": None,
            "reason": vr.reason,
        }

    baseline_violations = list(scan_row.baseline_violations or [])
    return {
        "scan_id": report.scan_id,
        "source_commit_sha": report.source_commit_sha or scan_row.source_commit_sha,
        "finding_id": vid,
        "file": (record.violation.file if record else db_finding.file),
        "rule_id": (record.violation.type if record else db_finding.rule_id),
        "wcag_criterion": (
            record.violation.wcag_criterion if record else db_finding.wcag_criterion
        ),
        "severity": (record.violation.severity if record else db_finding.severity),
        "current_verification_status": (
            record.final_status if record else "detected_only"
        ),
        "baseline": {
            "axe_score": (
                scan_row.baseline_score
                if scan_row.baseline_score is not None
                else report.overall_score_before
            ),
            "baseline_violations_count": len(baseline_violations),
            "baseline_violations": baseline_violations,
        },
        "post_patch": latest_post_patch,
        "attempt_history": attempt_evidence,
    }


def main() -> None:
    """Run the read-only CodeGuard MCP server over stdio."""
    mcp_server.run(transport="stdio")


if __name__ == "__main__":
    main()
