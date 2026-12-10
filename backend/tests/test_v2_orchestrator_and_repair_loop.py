"""Tests for CodeGuard V2 Phase 1 (durable persistence & resume) and Phase 2 (bounded repair loop fixture)."""
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch
import uuid

import pytest

from app.db.engine import init_db
from app.db.repository import create_or_update_scan, get_scan_row, mark_stage_completed
from app.models.schemas import (
    DiagnosedViolation,
    FailureCategory,
    ProposedFix,
    ViolationCategory,
)
from app.services.orchestrator import run_orchestrated_scan
from app.services.sandbox_client import create_sandbox, destroy_sandbox, run_command
from app.state import scans

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "repair_loop_fixture"


@pytest.mark.asyncio
async def test_phase1_worker_restart_resumes_without_repeating_completed_stages():
    """Verify restarting/clearing memory resumes from PostgreSQL/SQLite without re-running completed stages."""
    await init_db()
    scan_id = f"scan_v2_resume_{uuid.uuid4().hex[:8]}"

    await create_or_update_scan(
        scan_id=scan_id,
        repo_url="https://github.com/example/clinic",
        branch="main",
        source_commit_sha="deadbeef1234567890",
        repo_path=str(FIXTURE_DIR),
        status="prepared",
        current_stage="detect",
        scannable_files=["src/App.tsx"],
        scan_batch=[{"file": "src/App.tsx", "chunk_index": 0, "content": "<img src='/clinic-logo.png' />", "start_line": 7}],
    )

    diag = DiagnosedViolation(
        id="viol_01",
        file="src/App.tsx",
        line=7,
        type="image-alt",
        severity="critical",
        description="Image missing alt attribute",
        context_snippet='<img src="/clinic-logo.png" />',
        wcag_criterion="1.1.1 Non-text Content",
        category=ViolationCategory.MISSING_ALT_TEXT,
        severity_score=8,
        priority_rank=1,
        root_cause="Missing alt attribute on <img>",
        affected_element="img",
        user_impact="Screen readers cannot describe image",
        fix_strategy="Add descriptive alt attribute",
    )

    with patch("app.services.orchestrator.detect_violations", new_callable=AsyncMock) as mock_detect, \
         patch("app.services.orchestrator.diagnose_all", new_callable=AsyncMock) as mock_diag, \
         patch("app.services.orchestrator.generate_all_explanations", new_callable=AsyncMock) as mock_exp, \
         patch("app.services.orchestrator.generate_all_fixes", new_callable=AsyncMock) as mock_fix, \
         patch("app.services.orchestrator.get_baseline_score", new_callable=AsyncMock, return_value=None), \
         patch("app.services.orchestrator.verify_all_fixes", new_callable=AsyncMock, return_value=[]), \
         patch("app.services.orchestrator.calculate_overall_improvement", new_callable=AsyncMock, return_value={}), \
         patch("app.services.orchestrator.generate_executive_summary", new_callable=AsyncMock, return_value="Summary"), \
         patch("app.services.orchestrator.save_report_files"):

        mock_detect.return_value = [diag]
        mock_diag.return_value = [diag]
        mock_exp.return_value = [diag]
        mock_fix.return_value = []

        # Simulate worker completing 'detect' and 'diagnose', then crashing before 'repair'
        from app.services.orchestrator import _persist_findings
        await _persist_findings(scan_id, [diag], str(FIXTURE_DIR))
        await mark_stage_completed(scan_id, "detect", next_stage="diagnose")
        await mark_stage_completed(scan_id, "diagnose", next_stage="repair")

        # Simulate process restart by wiping in-memory state
        scans.clear()

        await run_orchestrated_scan(scan_id)

        # Completed stages must NOT be repeated
        mock_detect.assert_not_awaited()
        mock_diag.assert_not_awaited()
        mock_exp.assert_not_awaited()
        # Remaining stages MUST execute
        mock_fix.assert_awaited_once_with(scan_id)

    row = await get_scan_row(scan_id)
    assert row is not None
    assert row.status == "completed"
    assert row.source_commit_sha == "deadbeef1234567890"
    assert set(row.completed_stages) >= {"detect", "diagnose", "repair", "verify", "review"}


@pytest.mark.asyncio
async def test_phase2_live_fixture_fail_then_revise_then_pass():
    """Live fixture: Attempt 1 fails verification -> RepairAgent revises with FailureCategory -> Attempt 2 passes."""
    await init_db()
    scan_id = f"scan_v2_loop_{uuid.uuid4().hex[:8]}"

    await create_or_update_scan(
        scan_id=scan_id,
        repo_url="https://github.com/example/repair-loop-fixture",
        branch="main",
        source_commit_sha="cafebabe1234",
        repo_path=str(FIXTURE_DIR),
        status="prepared",
        current_stage="repair",
        scannable_files=["src/App.tsx"],
        scan_batch=[{"file": "src/App.tsx", "chunk_index": 0, "content": '<img src="/clinic-logo.png" />', "start_line": 7}],
    )

    diag = DiagnosedViolation(
        id="viol_01",
        file="src/App.tsx",
        line=7,
        type="image-alt",
        severity="critical",
        description="Images must have an alt attribute.",
        context_snippet='<img src="/clinic-logo.png" />',
        wcag_criterion="1.1.1 Non-text Content",
        category=ViolationCategory.MISSING_ALT_TEXT,
        severity_score=8,
        priority_rank=1,
        root_cause="Missing alt attribute on <img>.",
        affected_element="img",
        user_impact="Screen readers announce filename.",
        fix_strategy="Add alt attribute.",
    )
    from app.services.orchestrator import _persist_findings
    await _persist_findings(scan_id, [diag], str(FIXTURE_DIR))
    await mark_stage_completed(scan_id, "detect", next_stage="diagnose")
    await mark_stage_completed(scan_id, "diagnose", next_stage="repair")

    # Attempt 1: flawed patch (adds className instead of alt) -> fails real local sandbox AST check!
    flawed_fix = ProposedFix(
        fix_id="fix_viol_01",
        violation_id="viol_01",
        file="src/App.tsx",
        line_start=7,
        line_end=7,
        original_lines='<img src="/clinic-logo.png" />',
        fixed_lines='<img src="/clinic-logo.png" className="logo" />',
        diff='- <img src="/clinic-logo.png" />\n+ <img src="/clinic-logo.png" className="logo" />',
        explanation_of_change="Added className.",
        status="proposed",
    )

    # Attempt 2: revised patch after receiving FailureCategory.TARGET_VIOLATION_PERSISTS -> passes!
    good_fix = ProposedFix(
        fix_id="fix_viol_01",
        violation_id="viol_01",
        file="src/App.tsx",
        line_start=7,
        line_end=7,
        original_lines='<img src="/clinic-logo.png" />',
        fixed_lines='<img src="/clinic-logo.png" alt="Clinic Logo" />',
        diff='- <img src="/clinic-logo.png" />\n+ <img src="/clinic-logo.png" alt="Clinic Logo" />',
        explanation_of_change="Added descriptive alt attribute.",
        status="proposed",
    )

    with patch("app.services.orchestrator.generate_all_fixes", new_callable=AsyncMock, return_value=[flawed_fix]), \
         patch("app.services.orchestrator.generate_fix", new_callable=AsyncMock, return_value=good_fix) as mock_revise, \
         patch("app.services.orchestrator.generate_executive_summary", new_callable=AsyncMock, return_value="Fixed on revision 2"), \
         patch("app.services.orchestrator.save_report_files"), \
         patch("app.services.sandbox_orchestrator.settings.NEBIUS_SANDBOX_DEFAULT_IMAGE", "local"):

        scans.clear()
        await run_orchestrated_scan(scan_id)

        # Verify RepairAgent received the FailureCategory feedback
        mock_revise.assert_awaited_once()
        kwargs = mock_revise.call_args.kwargs
        assert kwargs["failure_category"] == FailureCategory.TARGET_VIOLATION_PERSISTS.value
        assert kwargs["previous_attempt"].fix_id == "fix_viol_01"

    row = await get_scan_row(scan_id)
    assert row is not None
    assert row.revisions_used == 1
    attempts = sorted(row.patch_attempts, key=lambda a: a.attempt_number)
    assert len(attempts) == 2
    assert attempts[0].attempt_number == 1
    assert attempts[0].failure_category == FailureCategory.TARGET_VIOLATION_PERSISTS.value
    assert attempts[0].verification is not None
    assert attempts[0].verification.verified is False

    assert attempts[1].attempt_number == 2
    assert attempts[1].verification is not None
    assert attempts[1].verification.verified is True
    assert attempts[1].verification.target_resolved is True


@pytest.mark.asyncio
async def test_sandbox_strips_sensitive_credentials(monkeypatch):
    """Ensure host LLM/GitHub/DB credentials are never exposed inside local sandboxes."""
    monkeypatch.setenv("NEBIUS_TOKEN_FACTORY_API_KEY", "secret-nebius-key")
    monkeypatch.setenv("GITHUB_TOKEN", "secret-gh-token")
    handle = await create_sandbox(image="local")
    try:
        res = await run_command(
            handle.sandbox_id,
            'python -c "import os, json; print(json.dumps({k: os.environ.get(k) for k in [\'NEBIUS_TOKEN_FACTORY_API_KEY\', \'GITHUB_TOKEN\']}))"',
        )
        assert res.exit_code == 0
        env_dump = json.loads(res.stdout.strip())
        assert env_dump["NEBIUS_TOKEN_FACTORY_API_KEY"] is None
        assert env_dump["GITHUB_TOKEN"] is None
    finally:
        await destroy_sandbox(handle.sandbox_id)
