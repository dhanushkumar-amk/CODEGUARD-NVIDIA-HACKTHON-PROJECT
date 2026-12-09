from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.models.schemas import ProposedFix, VerificationResult
from app.services import fixer_service, verification_service


@pytest.mark.asyncio
async def test_revision_replaces_original_only_after_verification(monkeypatch):
    initial = ProposedFix(fix_id="fix_1", violation_id="1", file="app.tsx", diff="first patch")
    revised = initial.model_copy(update={"diff": "revised patch"})
    diagnosis = SimpleNamespace(id="1")
    scan = {"repo_path": "/repo", "fixes": [initial], "diagnosed_violations": [diagnosis]}
    verify = AsyncMock(side_effect=[
        VerificationResult(fix_id="fix_1", verified=False, reason="regression_tests_failed"),
        VerificationResult(fix_id="fix_1", verified=True),
    ])
    generate = AsyncMock(return_value=revised)
    monkeypatch.setattr(verification_service, "get_scan", lambda _: scan)
    monkeypatch.setattr(verification_service, "get_baseline_score", AsyncMock(return_value=80))
    monkeypatch.setattr(verification_service, "_notify_verification_progress", AsyncMock())
    monkeypatch.setattr(verification_service, "verify_single_fix", verify)
    monkeypatch.setattr(fixer_service, "generate_fix", generate)

    results = await verification_service.verify_all_fixes("scan")

    generate.assert_awaited_once_with(
        diagnosis, "/repo", "scan", verification_feedback="The repository regression tests failed."
    )
    assert [call.args[0] for call in verify.await_args_list] == [initial, revised]
    assert scan["fixes"] == [revised]
    assert [attempt.outcome for attempt in results[0].attempts] == ["unverified", "verified"]
