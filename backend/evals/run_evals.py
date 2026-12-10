"""CodeGuard V2 Phase 5 Evaluation Harness.

Compares Mode A (one-shot, 0 revisions) vs. Mode B (bounded revision: max 1/finding,
max 5/scan) across the 20 labeled accessibility fixtures using the real state-machine
orchestrator, PostgreSQL/SQLite persistence, and sandbox verification engine.

Usage:
    python -m evals.run_evals                 # live LLM if key configured, else replay
    python -m evals.run_evals --engine live
    python -m evals.run_evals --engine replay
"""
from __future__ import annotations

import argparse
import asyncio
import csv
from datetime import datetime, timezone
import difflib
import json
import math
from pathlib import Path
import time
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, patch
import uuid

from app.config import settings
from app.db.engine import init_db
from app.db.repository import create_or_update_scan, get_scan_row, mark_stage_completed
from app.models.schemas import (
    DiagnosedViolation,
    ProposedFix,
    ViolationCategory,
)
from app.services.fixer_service import generate_all_fixes as real_generate_all_fixes
from app.services.fixer_service import generate_fix as real_generate_fix
from app.services.llm_client import get_scan_usage_stats
from app.services.orchestrator import _persist_findings, run_orchestrated_scan
from app.services.sandbox_orchestrator import cleanup_scan_sandboxes
from app.state import scans

EVALS_DIR = Path(__file__).resolve().parent
FIXTURES_DIR = EVALS_DIR / "fixtures"
MANIFEST_PATH = FIXTURES_DIR / "manifest.json"
RESULTS_JSON_PATH = EVALS_DIR / "results.json"
RESULTS_CSV_PATH = EVALS_DIR / "results.csv"
RESULTS_MD_PATH = EVALS_DIR / "RESULTS.md"


def load_manifest() -> List[Dict[str, Any]]:
    """Load the 20 labeled accessibility fixture definitions."""
    if not MANIFEST_PATH.exists():
        from evals.build_fixtures import materialize_fixtures

        materialize_fixtures()
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def compute_percentile(values: List[float], pct: float) -> float:
    """Compute linear-interpolated percentile (p50/p95) from run durations."""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 4)
    k = (len(ordered) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(ordered[int(k)], 4)
    return round(ordered[f] + (ordered[c] - ordered[f]) * (k - f), 4)


def _make_unified_diff(file_path: str, old_line: str, new_line: str) -> str:
    return "".join(
        difflib.unified_diff(
            [old_line + "\n"],
            [new_line + "\n"],
            fromfile=f"a/{file_path}",
            tofile=f"b/{file_path}",
        )
    )


def _build_diagnosed(spec: Dict[str, Any]) -> DiagnosedViolation:
    raw_cat = spec.get("category", "OTHER")
    try:
        category = ViolationCategory(raw_cat)
    except Exception:
        category = ViolationCategory.OTHER

    return DiagnosedViolation(
        id="viol_01",
        file=spec["file"],
        line=spec["line"],
        type=spec["rule_id"],
        severity=spec["severity"],
        description=spec["description"],
        context_snippet=spec["snippet"],
        source="rule",
        wcag_criterion=spec["wcag_criterion"],
        category=category,
        severity_score=9 if spec["severity"] == "critical" else 7,
        priority_rank=1,
        root_cause=spec["description"],
        affected_element=spec["rule_id"],
        user_impact=f"Users relying on assistive technology fail WCAG {spec['wcag_criterion']}.",
        fix_strategy=f"Remediate {spec['rule_id']} in {spec['file']} line {spec['line']}.",
    )


def _build_replay_fix(spec: Dict[str, Any], attempt: int) -> ProposedFix:
    fixed_snippet = (
        spec["simulated_pass1_patch"] if attempt == 1 else spec["simulated_pass2_patch"]
    )
    status = "proposed"
    return ProposedFix(
        fix_id="fix_viol_01",
        violation_id="viol_01",
        file=spec["file"],
        line_start=spec["line"],
        line_end=spec["line"],
        original_lines=spec["snippet"],
        fixed_lines=fixed_snippet,
        diff=_make_unified_diff(spec["file"], spec["snippet"], fixed_snippet),
        explanation_of_change=(
            f"Pass {attempt} remediation for {spec['rule_id']} ({spec['wcag_criterion']})."
        ),
        status=status,
    )


async def _evaluate_single_fixture(
    spec: Dict[str, Any],
    mode_name: str,
    max_revs_finding: int,
    max_revs_scan: int,
    engine: str,
    initial_live_cache: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Run one fixture through orchestrator.run_orchestrated_scan for Mode A or B."""
    await init_db()
    fixture_dir = FIXTURES_DIR / spec["id"]
    target_path = fixture_dir / spec["file"]
    file_content = target_path.read_text(encoding="utf-8")

    scan_id = f"eval_{mode_name}_{spec['id'][:12]}_{uuid.uuid4().hex[:6]}"
    await create_or_update_scan(
        scan_id=scan_id,
        repo_url=f"https://github.com/codeguard-evals/{spec['id']}",
        branch="main",
        source_commit_sha=f"eval-{spec['id']}-sha",
        repo_path=str(fixture_dir),
        status="prepared",
        current_stage="repair",
        scannable_files=[spec["file"]],
        scan_batch=[
            {
                "file": spec["file"],
                "chunk_index": 0,
                "content": file_content,
                "start_line": 1,
            }
        ],
    )

    diag = _build_diagnosed(spec)
    await _persist_findings(scan_id, [diag], str(fixture_dir))
    await mark_stage_completed(scan_id, "detect", next_stage="diagnose")
    await mark_stage_completed(scan_id, "diagnose", next_stage="repair")

    orig_finding_revs = settings.MAX_REVISIONS_PER_FINDING
    orig_scan_revs = settings.MAX_REVISIONS_PER_SCAN
    settings.MAX_REVISIONS_PER_FINDING = max_revs_finding
    settings.MAX_REVISIONS_PER_SCAN = max_revs_scan

    cached_pass1_cost = 0.0

    async def _gen_all(sid: str):
        nonlocal cached_pass1_cost
        if engine == "live":
            if spec["id"] in initial_live_cache:
                # Guarantee identical initial inputs & pass-1 patch between Mode A and Mode B
                entry = initial_live_cache[spec["id"]]
                cached_pass1_cost = float(entry.get("cost_usd", 0.0))
                return [fx.model_copy(deep=True) for fx in entry["fixes"]]
            fixes = await real_generate_all_fixes(sid)
            pass1_cost = float(get_scan_usage_stats(sid).get("total_cost_usd", 0.0))
            initial_live_cache[spec["id"]] = {
                "fixes": [fx.model_copy(deep=True) for fx in fixes],
                "cost_usd": pass1_cost,
            }
            return fixes
        return [_build_replay_fix(spec, attempt=1)]

    async def _gen_rev(
        diagnosed: DiagnosedViolation,
        repo_path: str,
        scan_id: Optional[str] = None,
        previous_attempt: Optional[ProposedFix] = None,
        failure_category: Optional[str] = None,
        failure_reason_feedback: Optional[str] = None,
    ):
        if engine == "live":
            return await real_generate_fix(
                diagnosed=diagnosed,
                repo_path=repo_path,
                scan_id=scan_id,
                previous_attempt=previous_attempt,
                failure_category=failure_category,
                failure_reason_feedback=failure_reason_feedback,
            )
        return _build_replay_fix(spec, attempt=2)

    t0 = time.perf_counter()
    try:
        with patch("app.services.orchestrator.generate_all_fixes", side_effect=_gen_all), \
             patch("app.services.orchestrator.generate_fix", side_effect=_gen_rev), \
             patch("app.services.orchestrator.generate_executive_summary", new_callable=AsyncMock, return_value="Eval summary"), \
             patch("app.services.orchestrator.save_report_files"), \
             patch("app.services.sandbox_orchestrator.settings.NEBIUS_SANDBOX_DEFAULT_IMAGE", "local"):
            scans.clear()
            await run_orchestrated_scan(scan_id)
    finally:
        await cleanup_scan_sandboxes(scan_id)
        settings.MAX_REVISIONS_PER_FINDING = orig_finding_revs
        settings.MAX_REVISIONS_PER_SCAN = orig_scan_revs

    elapsed = round(time.perf_counter() - t0, 4)
    row = await get_scan_row(scan_id)
    usage = get_scan_usage_stats(scan_id)

    attempts = sorted(row.patch_attempts, key=lambda a: a.attempt_number) if row else []
    att1 = next((a for a in attempts if a.attempt_number == 1), None)
    att_last = attempts[-1] if attempts else None

    first_pass_verified = bool(att1 and att1.verification and att1.verification.verified)
    final_verified = bool(att_last and att_last.verification and att_last.verification.verified)

    # Regressions count: post-patch score lower than baseline or explicit NEW_REGRESSION_INTRODUCED
    regressions = 0
    for a in attempts:
        vr = a.verification
        if vr and (
            vr.failure_category == "NEW_REGRESSION_INTRODUCED"
            or (
                vr.axe_score_before is not None
                and vr.axe_score_after is not None
                and vr.axe_score_after < vr.axe_score_before
            )
        ):
            regressions += 1

    cost_usd = round(cached_pass1_cost + float(usage.get("total_cost_usd", 0.0)), 6)
    return {
        "fixture_id": spec["id"],
        "group": spec["group"],
        "rule_id": spec["rule_id"],
        "mode": mode_name,
        "attempts": len(attempts),
        "first_pass_verified": first_pass_verified,
        "final_verified": final_verified,
        "failure_category_pass1": att1.failure_category if att1 else None,
        "final_failure_category": att_last.failure_category if att_last else None,
        "regressions": regressions,
        "elapsed_seconds": elapsed,
        "cost_usd": cost_usd,
    }


def summarize_mode(mode_name: str, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute Mode A or Mode B aggregate benchmark statistics."""
    n = len(rows)
    first_pass_count = sum(1 for r in rows if r["first_pass_verified"])
    final_verified_count = sum(1 for r in rows if r["final_verified"])
    total_regressions = sum(r["regressions"] for r in rows)
    durations = [float(r["elapsed_seconds"]) for r in rows]
    total_cost = round(sum(float(r["cost_usd"]) for r in rows), 6)

    return {
        "mode": mode_name,
        "fixtures_total": n,
        "first_pass_verified_count": first_pass_count,
        "first_pass_verified_rate_pct": round((first_pass_count / max(1, n)) * 100.0, 2),
        "final_verified_count": final_verified_count,
        "final_verified_rate_pct": round((final_verified_count / max(1, n)) * 100.0, 2),
        "regression_count": total_regressions,
        "p50_seconds": compute_percentile(durations, 50.0),
        "p95_seconds": compute_percentile(durations, 95.0),
        "total_cost_usd": total_cost,
        "cost_per_verified_fix_usd": (
            round(total_cost / final_verified_count, 6) if final_verified_count > 0 else 0.0
        ),
    }


def write_results_artifacts(
    summary: Dict[str, Any],
    all_rows: List[Dict[str, Any]],
    command_str: str,
) -> None:
    """Persist JSON, CSV, and Markdown benchmark artifacts under backend/evals/."""
    EVALS_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_JSON_PATH.write_text(
        json.dumps({"command": command_str, "summary": summary, "runs": all_rows}, indent=2) + "\n",
        encoding="utf-8",
    )

    fieldnames = [
        "mode",
        "fixture_id",
        "group",
        "rule_id",
        "attempts",
        "first_pass_verified",
        "final_verified",
        "failure_category_pass1",
        "final_failure_category",
        "regressions",
        "elapsed_seconds",
        "cost_usd",
    ]
    with RESULTS_CSV_PATH.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(fp, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_rows)

    mode_a = summary["mode_a"]
    mode_b = summary["mode_b"]

    md_lines = [
        "# CodeGuard V2 — Evaluation Results (20 Labeled Accessibility Fixtures)",
        "",
        f"- **Generated:** {summary['timestamp']}",
        f"- **Engine:** `{summary['engine']}`",
        f"- **Model ID:** `{summary['model_id']}`",
        f"- **Command:** `{command_str}`",
        "",
        "## Mode A (One-Shot) vs. Mode B (Bounded Revision)",
        "",
        "| Metric | Mode A — One-Shot (0 revisions) | Mode B — Bounded Revision (1/finding, 5/scan) |",
        "|---|---:|---:|",
        f"| First-pass verified-fix rate | {mode_a['first_pass_verified_rate_pct']}% ({mode_a['first_pass_verified_count']}/{mode_a['fixtures_total']}) | {mode_b['first_pass_verified_rate_pct']}% ({mode_b['first_pass_verified_count']}/{mode_b['fixtures_total']}) |",
        f"| Final verified-fix rate | {mode_a['final_verified_rate_pct']}% ({mode_a['final_verified_count']}/{mode_a['fixtures_total']}) | {mode_b['final_verified_rate_pct']}% ({mode_b['final_verified_count']}/{mode_b['fixtures_total']}) |",
        f"| Regression count | {mode_a['regression_count']} | {mode_b['regression_count']} |",
        f"| p50 run time | {mode_a['p50_seconds']}s | {mode_b['p50_seconds']}s |",
        f"| p95 run time | {mode_a['p95_seconds']}s | {mode_b['p95_seconds']}s |",
        f"| Total spend (USD) | ${mode_a['total_cost_usd']:.6f} | ${mode_b['total_cost_usd']:.6f} |",
        f"| Cost per verified fix (USD) | ${mode_a['cost_per_verified_fix_usd']:.6f} | ${mode_b['cost_per_verified_fix_usd']:.6f} |",
        "",
        "## Per-Fixture Breakdown",
        "",
        "| Fixture | Rule | Mode A Pass 1 | Mode B Attempts | Mode B Final | Mode B Failure / Notes | Mode B Time |",
        "|---|---|---|---:|---|---|---:|",
    ]

    by_mode_a = {r["fixture_id"]: r for r in all_rows if r["mode"] == "mode_a_one_shot"}
    by_mode_b = {r["fixture_id"]: r for r in all_rows if r["mode"] == "mode_b_bounded_revision"}
    for fid, rb in by_mode_b.items():
        ra = by_mode_a[fid]
        a_status = "PASS" if ra["final_verified"] else f"FAIL ({ra['final_failure_category'] or 'failed'})"
        b_status = "PASS" if rb["final_verified"] else f"FAIL ({rb['final_failure_category'] or 'failed'})"
        note = rb["failure_category_pass1"] or "clean first pass"
        md_lines.append(
            f"| `{fid}` | `{rb['rule_id']}` | {a_status} | {rb['attempts']} | {b_status} | {note} | {rb['elapsed_seconds']}s |"
        )

    md_lines.extend(
        [
            "",
            "Raw artifacts: [results.json](./results.json) · [results.csv](./results.csv)",
        ]
    )
    RESULTS_MD_PATH.write_text("\n".join(md_lines) + "\n", encoding="utf-8")


async def run_benchmark(engine: str = "auto", write_files: bool = True) -> Dict[str, Any]:
    """Execute Mode A and Mode B across all 20 fixtures and optionally write reports."""
    resolved_engine = engine
    if resolved_engine == "auto":
        resolved_engine = "live" if settings.NEBIUS_TOKEN_FACTORY_API_KEY else "replay"

    manifest = load_manifest()
    initial_live_cache: Dict[str, Dict[str, Any]] = {}

    rows_a: List[Dict[str, Any]] = []
    for spec in manifest:
        rows_a.append(
            await _evaluate_single_fixture(
                spec=spec,
                mode_name="mode_a_one_shot",
                max_revs_finding=0,
                max_revs_scan=0,
                engine=resolved_engine,
                initial_live_cache=initial_live_cache,
            )
        )

    rows_b: List[Dict[str, Any]] = []
    for spec in manifest:
        rows_b.append(
            await _evaluate_single_fixture(
                spec=spec,
                mode_name="mode_b_bounded_revision",
                max_revs_finding=1,
                max_revs_scan=5,
                engine=resolved_engine,
                initial_live_cache=initial_live_cache,
            )
        )

    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "engine": resolved_engine,
        "model_id": settings.NEMOTRON_ULTRA_MODEL_ID,
        "mode_a": summarize_mode("mode_a_one_shot", rows_a),
        "mode_b": summarize_mode("mode_b_bounded_revision", rows_b),
    }

    if write_files:
        cmd = f"python -m evals.run_evals --engine {resolved_engine}"
        write_results_artifacts(summary, rows_a + rows_b, cmd)

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run CodeGuard V2 20-fixture eval suite")
    parser.add_argument(
        "--engine",
        choices=["auto", "live", "replay"],
        default="auto",
        help="Execution engine: live Nebius LLM + sandbox, replay deterministic fixtures, or auto.",
    )
    args = parser.parse_args()
    summary = asyncio.run(run_benchmark(engine=args.engine, write_files=True))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
