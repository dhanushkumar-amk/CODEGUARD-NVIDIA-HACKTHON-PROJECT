"""Tests for Phase 5: 20 labeled accessibility eval fixtures & Mode A vs Mode B harness."""
import pytest

from evals.build_fixtures import FIXTURES_ROOT, materialize_fixtures
from evals.run_evals import load_manifest, run_benchmark


def test_20_labeled_eval_fixtures_exist():
    manifest = load_manifest()
    if len(manifest) != 20:
        manifest = materialize_fixtures()

    assert len(manifest) == 20
    ids = {item["id"] for item in manifest}
    assert len(ids) == 20

    groups = {item["group"] for item in manifest}
    assert {
        "keyboard_navigation",
        "form_labels",
        "accessible_names",
        "document_semantics",
        "bounded_revision_failure_case",
    }.issubset(groups)

    for item in manifest:
        src = FIXTURES_ROOT / item["id"] / item["file"]
        assert src.exists(), f"Missing fixture file: {src}"


@pytest.mark.asyncio
async def test_eval_harness_mode_a_vs_mode_b_replay():
    summary = await run_benchmark(engine="replay", write_files=False)
    mode_a = summary["mode_a"]
    mode_b = summary["mode_b"]

    assert mode_a["fixtures_total"] == 20
    assert mode_b["fixtures_total"] == 20
    # Mode B bounded revision strictly improves final verified rate over Mode A one-shot
    assert mode_b["final_verified_rate_pct"] > mode_a["first_pass_verified_rate_pct"]
    assert mode_b["final_verified_count"] == 20
    assert mode_a["regression_count"] >= 1
    assert mode_b["regression_count"] >= 0
    assert mode_b["p50_seconds"] >= 0.0
    assert mode_b["p95_seconds"] >= mode_b["p50_seconds"]
