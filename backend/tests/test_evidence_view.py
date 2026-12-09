from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
import pytest

from app.main import app
from app.models.schemas import ScanReport, Violation
from app.routers.report import get_scan_report
from app.services import evidence_view_service


@pytest.mark.parametrize(
    ("output", "status"),
    [
        ('{"panels":[{"type":"FindingList","finding_ids":["keyboard"]}]}', 200),
        ('{"panels":[{"type":"FindingList","finding_ids":["another-scan"]}]}', 503),
        ('{"panels":[{"type":"PatchDiff","finding_ids":["keyboard"]}]}', 503),
        ('{"panels":[{"type":"FindingList","finding_ids":["keyboard"],"on":{"click":"create-pr"}}]}', 503),
    ],
)
def test_evidence_endpoint_only_accepts_existing_read_only_evidence(monkeypatch, output, status):
    report = ScanReport(
        scan_id="scan", repo_url="https://github.com/example/app",
        violations=[Violation(
            id="keyboard", file="App.tsx", type="keyboard", description="Missing keyboard handling"
        )],
    )
    monkeypatch.setattr(
        "app.routers.report.get_scan_report",
        AsyncMock(spec=get_scan_report, return_value=report),
    )
    evidence_view_service._recent_requests.clear()
    with patch.object(evidence_view_service, "call_nemotron_fast", AsyncMock(return_value=output)):
        response = TestClient(app).post(
            "/api/report/scan/evidence-view", json={"question": "Show keyboard findings"}
        )

    assert response.status_code == status
    if status == 200:
        assert response.json() == {"panels": [{"type": "FindingList", "finding_ids": ["keyboard"]}]}
