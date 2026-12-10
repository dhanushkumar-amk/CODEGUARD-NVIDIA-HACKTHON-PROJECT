"""Phase 4 integration tests for the read-only CodeGuard MCP server."""
import json
from pathlib import Path
import uuid

from fastapi.testclient import TestClient
import pytest

from mcp.server.mcpserver.exceptions import ToolError

from app.db.engine import init_db
from app.db.repository import (
    create_or_update_scan,
    save_findings,
    save_patch_attempt,
    save_verification_result,
    update_scan_fields,
)
from app.main import app
from app.mcp_server import mcp_server
from app.models.schemas import FailureCategory
from app.state import scans

client = TestClient(app)
FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "repair_loop_fixture"


def _extract_tool_json(call_result) -> dict:
    """Extract JSON dict returned by MCPServer.call_tool."""
    assert not getattr(call_result, "isError", False), f"MCP error: {call_result}"
    structured = getattr(call_result, "structuredContent", None)
    if structured is not None:
        return structured
    content = getattr(call_result, "content", [])
    assert content, "Expected non-empty MCP text content"
    return json.loads(content[0].text)


async def _seed_two_attempt_scan() -> str:
    """Seed a persisted scan with Attempt 1 failing and Attempt 2 verified."""
    await init_db()
    scan_id = f"scan_mcp_{uuid.uuid4().hex[:8]}"
    commit_sha = "f00dbabe987654321"

    await create_or_update_scan(
        scan_id=scan_id,
        repo_url="https://github.com/example/repair-loop-fixture",
        branch="main",
        source_commit_sha=commit_sha,
        repo_path=str(FIXTURE_DIR),
        status="completed",
        current_stage="completed",
    )
    await update_scan_fields(
        scan_id,
        baseline_score=62.5,
        baseline_violations=[
            {"id": "image-alt", "file": "src/App.tsx", "impact": "critical"},
            {"id": "label", "file": "src/Form.tsx", "impact": "serious"},
        ],
        completed_stages=["detect", "diagnose", "repair", "verify", "review"],
        revisions_used=1,
    )
    await save_findings(
        scan_id,
        [
            {
                "violation_id": "viol_01",
                "file": "src/App.tsx",
                "line": 7,
                "rule_id": "image-alt",
                "wcag_criterion": "1.1.1 Non-text Content",
                "severity": "critical",
                "category": "MISSING_ALT_TEXT",
                "description": "Images must have an alt attribute.",
                "context_snippet": '<img src="/clinic-logo.png" />',
                "repair_brief": {
                    "finding_id": "viol_01",
                    "file": "src/App.tsx",
                    "line_start": 7,
                    "line_end": 7,
                    "wcag_criterion": "1.1.1 Non-text Content",
                    "root_cause": "Missing alt attribute on clinic logo <img>.",
                    "affected_element": "img",
                    "user_impact": "Screen readers cannot describe the logo.",
                    "fix_strategy": "Add meaningful alt text describing the clinic logo.",
                    "grounding_sources": ["https://www.w3.org/WAI/WCAG22/Understanding/non-text-content.html"],
                    "constraints": [],
                },
            },
            {
                "violation_id": "viol_02",
                "file": "src/Form.tsx",
                "line": 12,
                "rule_id": "label",
                "wcag_criterion": "3.3.2 Labels or Instructions",
                "severity": "serious",
                "category": "UNLABELED_FORM_FIELD",
                "description": "Form input is missing an associated label.",
                "context_snippet": '<input type="email" />',
                "repair_brief": {
                    "finding_id": "viol_02",
                    "file": "src/Form.tsx",
                    "line_start": 12,
                    "line_end": 12,
                    "wcag_criterion": "3.3.2 Labels or Instructions",
                    "root_cause": "Email input has no <label> or aria-label.",
                    "affected_element": "input",
                    "user_impact": "Assistive tech users do not know field purpose.",
                    "fix_strategy": "Associate a visible <label> with htmlFor.",
                    "grounding_sources": [],
                    "constraints": [],
                },
            },
        ],
    )

    att1 = await save_patch_attempt(
        scan_id=scan_id,
        violation_id="viol_01",
        attempt_number=1,
        source_commit_sha=commit_sha,
        file="src/App.tsx",
        line_start=7,
        line_end=7,
        original_lines='<img src="/clinic-logo.png" />',
        fixed_lines='<img src="/clinic-logo.png" className="logo" />',
        diff='- <img src="/clinic-logo.png" />\n+ <img src="/clinic-logo.png" className="logo" />',
        explanation="Added CSS className to img.",
        status="fix_failed",
        failure_category=FailureCategory.TARGET_VIOLATION_PERSISTS.value,
        failure_reason="Target image-alt violation persisted in axe-core audit.",
    )
    await save_verification_result(
        scan_id=scan_id,
        patch_attempt_id=att1.id,
        fix_id="fix_viol_01",
        violation_id="viol_01",
        sandbox_id="sb_att1",
        axe_score_before=62.5,
        axe_score_after=62.5,
        target_resolved=False,
        new_regressions=[],
        checks_passed=["patch-apply"],
        checks_failed=["axe-core"],
        checks_skipped=["regression-tests"],
        test_status="no_tests_found",
        tests_passed=None,
        verified=False,
        failure_category=FailureCategory.TARGET_VIOLATION_PERSISTS.value,
        reason="Target image-alt violation persisted in axe-core audit.",
    )

    att2 = await save_patch_attempt(
        scan_id=scan_id,
        violation_id="viol_01",
        attempt_number=2,
        source_commit_sha=commit_sha,
        file="src/App.tsx",
        line_start=7,
        line_end=7,
        original_lines='<img src="/clinic-logo.png" />',
        fixed_lines='<img src="/clinic-logo.png" alt="Clinic Logo" />',
        diff='- <img src="/clinic-logo.png" />\n+ <img src="/clinic-logo.png" alt="Clinic Logo" />',
        explanation="Added descriptive alt attribute.",
        status="verified",
    )
    await save_verification_result(
        scan_id=scan_id,
        patch_attempt_id=att2.id,
        fix_id="fix_viol_01",
        violation_id="viol_01",
        sandbox_id="sb_att2",
        axe_score_before=62.5,
        axe_score_after=100.0,
        target_resolved=True,
        new_regressions=[],
        checks_passed=["axe-core", "regression-tests"],
        checks_failed=[],
        checks_skipped=[],
        test_status="passed",
        tests_passed=True,
        verified=True,
        reason="Target defect resolved and regression tests passed.",
    )

    return scan_id


@pytest.mark.asyncio
async def test_mcp_exposes_only_three_read_only_tools():
    tools = await mcp_server.list_tools()
    tool_names = {t.name for t in tools}
    assert tool_names == {"list_findings", "get_patch_diff", "get_verification_evidence"}
    for tool in tools:
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False


@pytest.mark.asyncio
async def test_mcp_evidence_matches_report_api_and_answers_why_first_fix_failed():
    scan_id = await _seed_two_attempt_scan()
    # Force hydration from DB rather than leftover memory
    scans.clear()

    # Fetch REST report to ensure MCP answers from the exact same evidence
    rest_resp = client.get(f"/api/report/{scan_id}")
    assert rest_resp.status_code == 200
    report_json = rest_resp.json()

    # 1. list_findings with filters
    all_findings = _extract_tool_json(
        await mcp_server.call_tool("list_findings", {"scan_id": scan_id})
    )
    assert all_findings["total_matching"] == 2
    assert all_findings["source_commit_sha"] == report_json["source_commit_sha"]

    critical_only = _extract_tool_json(
        await mcp_server.call_tool(
            "list_findings",
            {"scan_id": scan_id, "severity": "critical", "wcag_rule": "image-alt"},
        )
    )
    assert critical_only["total_matching"] == 1
    assert critical_only["findings"][0]["finding_id"] == "viol_01"
    assert critical_only["findings"][0]["verification_status"] == "fixed_and_verified"
    assert "Missing alt attribute" in critical_only["findings"][0]["repair_brief"]["root_cause"]

    verified_only = _extract_tool_json(
        await mcp_server.call_tool(
            "list_findings",
            {"scan_id": scan_id, "verification_status": "verified"},
        )
    )
    assert [f["finding_id"] for f in verified_only["findings"]] == ["viol_01"]

    # 2. get_patch_diff for attempt 1 vs attempt 2
    diff_att1 = _extract_tool_json(
        await mcp_server.call_tool(
            "get_patch_diff",
            {"scan_id": scan_id, "finding_id": "viol_01", "attempt_number": 1},
        )
    )
    assert diff_att1["attempt_number"] == 1
    assert diff_att1["source_commit_sha"] == report_json["source_commit_sha"]
    assert 'className="logo"' in diff_att1["diff"]
    assert diff_att1["failure_category"] == "TARGET_VIOLATION_PERSISTS"
    assert diff_att1["verified"] is False

    diff_att2 = _extract_tool_json(
        await mcp_server.call_tool(
            "get_patch_diff",
            {"scan_id": scan_id, "finding_id": "viol_01", "attempt_number": 2},
        )
    )
    assert diff_att2["attempt_number"] == 2
    assert 'alt="Clinic Logo"' in diff_att2["diff"]
    assert diff_att2["verified"] is True

    # 3. get_verification_evidence answers "Why did the first fix fail?" matching report API
    evidence = _extract_tool_json(
        await mcp_server.call_tool(
            "get_verification_evidence",
            {"scan_id": scan_id, "finding_id": "viol_01"},
        )
    )
    assert evidence["baseline"]["axe_score"] == 62.5
    assert evidence["baseline"]["baseline_violations_count"] == 2
    assert evidence["post_patch"]["verified"] is True
    assert evidence["post_patch"]["axe_score_after"] == 100.0
    assert len(evidence["attempt_history"]) == 2

    first_attempt = evidence["attempt_history"][0]
    rest_first_attempt = report_json["attempt_history"]["viol_01"][0]
    assert first_attempt["attempt_number"] == 1
    assert first_attempt["verified"] is False
    assert first_attempt["failure_category"] == rest_first_attempt["failure_category"] == "TARGET_VIOLATION_PERSISTS"
    assert "persisted" in first_attempt["reason"].lower()
    assert first_attempt["checks_failed"] == rest_first_attempt["checks_failed"] == ["axe-core"]
    assert first_attempt["checks_skipped"] == rest_first_attempt["checks_skipped"] == ["regression-tests"]


@pytest.mark.asyncio
async def test_mcp_validates_scan_existence_and_access_on_every_call(monkeypatch):
    scan_id = await _seed_two_attempt_scan()

    # Non-existent scan_id must error across all 3 tools
    for tool_name, args in [
        ("list_findings", {"scan_id": "scan_does_not_exist"}),
        ("get_patch_diff", {"scan_id": "scan_does_not_exist", "finding_id": "viol_01"}),
        ("get_verification_evidence", {"scan_id": "scan_does_not_exist", "finding_id": "viol_01"}),
    ]:
        with pytest.raises(ToolError):
            await mcp_server.call_tool(tool_name, args)

    # Invalid scan_id format must error
    with pytest.raises(ToolError):
        await mcp_server.call_tool("list_findings", {"scan_id": "../bad/path"})

    # Access scope allowlist enforcement on every tool
    monkeypatch.setenv("CODEGUARD_MCP_ALLOWED_SCANS", "scan_other_only")
    for tool_name, args in [
        ("list_findings", {"scan_id": scan_id}),
        ("get_patch_diff", {"scan_id": scan_id, "finding_id": "viol_01"}),
        ("get_verification_evidence", {"scan_id": scan_id, "finding_id": "viol_01"}),
    ]:
        with pytest.raises(ToolError):
            await mcp_server.call_tool(tool_name, args)
