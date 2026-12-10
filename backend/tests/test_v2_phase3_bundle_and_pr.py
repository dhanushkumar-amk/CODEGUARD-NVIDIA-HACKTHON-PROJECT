"""Phase 3 tests: bundle verification, conflict blocking, approval lock, and idempotent draft PR."""
from pathlib import Path
from unittest.mock import AsyncMock, patch
import uuid

from fastapi.testclient import TestClient
import pytest

from app.db.engine import init_db
from app.db.repository import (
    create_or_update_scan,
    save_findings,
    save_patch_attempt,
    save_verification_result,
)
from app.main import app

client = TestClient(app)
FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "repair_loop_fixture"


@pytest.mark.asyncio
async def test_phase3_bundle_conflict_blocked_and_approved_draft_pr_idempotent():
    await init_db()
    scan_id = f"scan_p3_{uuid.uuid4().hex[:8]}"
    commit_sha = "abc1234567890"

    await create_or_update_scan(
        scan_id=scan_id,
        repo_url="https://github.com/example/clinic",
        branch="main",
        source_commit_sha=commit_sha,
        repo_path=str(FIXTURE_DIR),
        status="completed",
        current_stage="completed",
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
                "description": "Missing alt attribute",
                "context_snippet": '<img src="/clinic-logo.png" />',
            }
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
        diff="- old\n+ flawed",
        explanation="Attempt 1",
        status="failed",
        failure_category="TARGET_VIOLATION_PERSISTS",
        failure_reason="Still missing alt",
    )
    await save_verification_result(
        scan_id=scan_id,
        patch_attempt_id=att1.id,
        fix_id="fix_viol_01",
        violation_id="viol_01",
        sandbox_id="sb-1",
        axe_score_before=80.0,
        axe_score_after=80.0,
        target_resolved=False,
        new_regressions=[],
        checks_passed=[],
        checks_failed=["axe-core"],
        checks_skipped=[],
        test_status="no_tests_found",
        tests_passed=None,
        verified=False,
        failure_category="TARGET_VIOLATION_PERSISTS",
        reason="Still missing alt",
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
        diff="- old\n+ good",
        explanation="Attempt 2",
        status="proposed",
    )
    await save_verification_result(
        scan_id=scan_id,
        patch_attempt_id=att2.id,
        fix_id="fix_viol_01",
        violation_id="viol_01",
        sandbox_id="sb-2",
        axe_score_before=80.0,
        axe_score_after=100.0,
        target_resolved=True,
        new_regressions=[],
        checks_passed=["axe-core"],
        checks_failed=[],
        checks_skipped=["regression-tests"],
        test_status="no_tests_found",
        tests_passed=None,
        verified=True,
    )

    # 1. Verify report includes source_commit_sha and full 2-attempt history
    rep_resp = client.get(f"/api/report/{scan_id}")
    assert rep_resp.status_code == 200
    rep_data = rep_resp.json()
    assert rep_data["source_commit_sha"] == commit_sha
    assert len(rep_data["attempt_history"]["viol_01"]) == 2

    # 2. Conflicting bundle is blocked (selecting both att1 and att2 touches the same line)
    with patch("app.services.sandbox_orchestrator.settings.NEBIUS_SANDBOX_DEFAULT_IMAGE", "local"):
        conflict_resp = client.post(
            f"/api/report/{scan_id}/verify-bundle",
            json={"attempt_ids": [att1.id, att2.id]},
        )
    assert conflict_resp.status_code == 200
    conflict_data = conflict_resp.json()
    assert conflict_data["bundle_verified"] is False
    assert len(conflict_data["conflicts"]) > 0

    # Approving an unverified bundle returns 409 Conflict
    unverified_app = client.post(
        f"/api/report/{scan_id}/approve-bundle",
        json={
            "bundle_hash": conflict_data["bundle_hash"],
            "source_commit_sha": commit_sha,
            "confirmed": True,
        },
    )
    assert unverified_app.status_code == 409

    # 3. Valid single-patch bundle verifies cleanly
    with patch("app.services.sandbox_orchestrator.settings.NEBIUS_SANDBOX_DEFAULT_IMAGE", "local"):
        ok_resp = client.post(
            f"/api/report/{scan_id}/verify-bundle",
            json={"attempt_ids": [att2.id]},
        )
    assert ok_resp.status_code == 200
    ok_data = ok_resp.json()
    assert ok_data["bundle_verified"] is True
    bundle_hash = ok_data["bundle_hash"]

    # Commit SHA mismatch on approval returns 409 Conflict
    bad_sha_app = client.post(
        f"/api/report/{scan_id}/approve-bundle",
        json={
            "bundle_hash": bundle_hash,
            "source_commit_sha": "wrong_sha",
            "confirmed": True,
        },
    )
    assert bad_sha_app.status_code == 409

    # Matching commit SHA approval succeeds
    good_app = client.post(
        f"/api/report/{scan_id}/approve-bundle",
        json={
            "bundle_hash": bundle_hash,
            "source_commit_sha": commit_sha,
            "confirmed": True,
        },
    )
    assert good_app.status_code == 200
    assert good_app.json()["approved"] is True

    # 4. Creating PR opens draft PR once and is idempotent on repeat
    with patch(
        "app.services.github_service.create_remediation_pr",
        return_value={"status": "success", "pr_url": "https://github.com/example/clinic/pull/99", "files_changed": 1, "draft": True},
    ) as mock_pr:
        pr1 = client.post(
            f"/api/report/{scan_id}/create-pr",
            json={"bundle_hash": bundle_hash, "source_commit_sha": commit_sha},
        )
        assert pr1.status_code == 200
        assert pr1.json()["pr_url"] == "https://github.com/example/clinic/pull/99"
        assert pr1.json()["draft"] is True

        pr2 = client.post(
            f"/api/report/{scan_id}/create-pr",
            json={"bundle_hash": bundle_hash, "source_commit_sha": commit_sha},
        )
        assert pr2.status_code == 200
        assert pr2.json()["pr_url"] == "https://github.com/example/clinic/pull/99"
        assert pr2.json()["idempotent"] is True
        mock_pr.assert_called_once()
