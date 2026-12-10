"""Durable PostgreSQL/SQLite repository operations for CodeGuard V2."""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.db.engine import async_session_factory, init_db
from app.db.models import (
    BundleApprovalRow,
    FindingRow,
    PatchAttemptRow,
    ScanRow,
    VerificationResultRow,
)


async def create_or_update_scan(
    scan_id: str,
    repo_url: str,
    branch: str = "main",
    source_commit_sha: Optional[str] = None,
    repo_path: Optional[str] = None,
    status: str = "queued",
    current_stage: str = "init",
    scannable_files: Optional[List[str]] = None,
    scan_batch: Optional[List[Dict[str, Any]]] = None,
) -> ScanRow:
    """Create a scan record or update an existing one."""
    await init_db()
    async with async_session_factory() as session:
        row = await session.get(ScanRow, scan_id)
        if row is None:
            row = ScanRow(
                scan_id=scan_id,
                repo_url=repo_url,
                branch=branch,
                source_commit_sha=source_commit_sha,
                repo_path=repo_path,
                status=status,
                current_stage=current_stage,
                completed_stages=[],
                scannable_files=scannable_files or [],
                scan_batch=scan_batch or [],
            )
            session.add(row)
        else:
            row.repo_url = repo_url
            row.branch = branch
            if source_commit_sha is not None:
                row.source_commit_sha = source_commit_sha
            if repo_path is not None:
                row.repo_path = repo_path
            row.status = status
            row.current_stage = current_stage
            if scannable_files is not None:
                row.scannable_files = scannable_files
            if scan_batch is not None:
                row.scan_batch = scan_batch
        await session.commit()
        await session.refresh(row)
        return row


async def get_scan_row(scan_id: str) -> Optional[ScanRow]:
    """Fetch a scan with all related findings, patch attempts, verifications, and approvals."""
    await init_db()
    async with async_session_factory() as session:
        stmt = (
            select(ScanRow)
            .where(ScanRow.scan_id == scan_id)
            .options(
                selectinload(ScanRow.findings).selectinload(FindingRow.patch_attempts).selectinload(PatchAttemptRow.verification),
                selectinload(ScanRow.patch_attempts).selectinload(PatchAttemptRow.verification),
                selectinload(ScanRow.verification_results),
                selectinload(ScanRow.bundle_approvals),
            )
        )
        res = await session.execute(stmt)
        return res.scalar_one_or_none()


async def mark_stage_completed(
    scan_id: str,
    stage: str,
    next_stage: Optional[str] = None,
    status: Optional[str] = None,
) -> None:
    """Checkpoint a completed pipeline stage in durable storage."""
    await init_db()
    async with async_session_factory() as session:
        row = await session.get(ScanRow, scan_id)
        if row is None:
            return
        completed = list(row.completed_stages or [])
        if stage not in completed:
            completed.append(stage)
        row.completed_stages = completed
        if next_stage:
            row.current_stage = next_stage
        if status:
            row.status = status
        row.updated_at = datetime.now(timezone.utc)
        await session.commit()


async def update_scan_fields(scan_id: str, **fields: Any) -> Optional[ScanRow]:
    """Update arbitrary scalar/JSON columns on ScanRow."""
    await init_db()
    async with async_session_factory() as session:
        row = await session.get(ScanRow, scan_id)
        if row is None:
            return None
        for key, value in fields.items():
            if hasattr(row, key):
                setattr(row, key, value)
        row.updated_at = datetime.now(timezone.utc)
        await session.commit()
        await session.refresh(row)
        return row


async def save_findings(scan_id: str, findings_data: List[Dict[str, Any]]) -> List[FindingRow]:
    """Upsert findings (and optional RepairBriefs) for a scan."""
    await init_db()
    saved: List[FindingRow] = []
    async with async_session_factory() as session:
        for item in findings_data:
            v_id = item["violation_id"]
            pk = f"{scan_id}:{v_id}"
            row = await session.get(FindingRow, pk)
            if row is None:
                row = FindingRow(id=pk, scan_id=scan_id, **item)
                session.add(row)
            else:
                for k, val in item.items():
                    if hasattr(row, k):
                        setattr(row, k, val)
            saved.append(row)
        await session.commit()
    return saved


async def save_patch_attempt(
    scan_id: str,
    violation_id: str,
    attempt_number: int,
    source_commit_sha: Optional[str],
    file: str,
    line_start: Optional[int],
    line_end: Optional[int],
    original_lines: str,
    fixed_lines: str,
    diff: str,
    explanation: str,
    status: str = "proposed",
    failure_category: Optional[str] = None,
    failure_reason: Optional[str] = None,
) -> PatchAttemptRow:
    """Persist a patch attempt (attempt 1 or revision attempt 2) for a finding."""
    await init_db()
    finding_pk = f"{scan_id}:{violation_id}"
    attempt_pk = f"{scan_id}:{violation_id}:att_{attempt_number}"
    async with async_session_factory() as session:
        row = await session.get(PatchAttemptRow, attempt_pk)
        if row is None:
            row = PatchAttemptRow(
                id=attempt_pk,
                scan_id=scan_id,
                finding_id=finding_pk,
                violation_id=violation_id,
                attempt_number=attempt_number,
                source_commit_sha=source_commit_sha,
                file=file,
                line_start=line_start,
                line_end=line_end,
                original_lines=original_lines,
                fixed_lines=fixed_lines,
                diff=diff,
                explanation=explanation,
                status=status,
                failure_category=failure_category,
                failure_reason=failure_reason,
            )
            session.add(row)
        else:
            row.source_commit_sha = source_commit_sha
            row.file = file
            row.line_start = line_start
            row.line_end = line_end
            row.original_lines = original_lines
            row.fixed_lines = fixed_lines
            row.diff = diff
            row.explanation = explanation
            row.status = status
            row.failure_category = failure_category
            row.failure_reason = failure_reason
        await session.commit()
        await session.refresh(row)
        return row


async def save_verification_result(
    scan_id: str,
    patch_attempt_id: str,
    fix_id: str,
    violation_id: Optional[str],
    sandbox_id: Optional[str],
    axe_score_before: Optional[float],
    axe_score_after: Optional[float],
    target_resolved: bool,
    new_regressions: List[Dict[str, Any]],
    checks_passed: List[str],
    checks_failed: List[str],
    checks_skipped: List[str],
    test_status: Optional[str],
    tests_passed: Optional[bool],
    verified: bool,
    failure_category: Optional[str] = None,
    reason: Optional[str] = None,
) -> VerificationResultRow:
    """Persist structured verification evidence for a patch attempt."""
    await init_db()
    verif_pk = f"{patch_attempt_id}:verif"
    async with async_session_factory() as session:
        row = await session.get(VerificationResultRow, verif_pk)
        if row is None:
            row = VerificationResultRow(
                id=verif_pk,
                scan_id=scan_id,
                patch_attempt_id=patch_attempt_id,
                fix_id=fix_id,
                violation_id=violation_id,
                sandbox_id=sandbox_id,
                axe_score_before=axe_score_before,
                axe_score_after=axe_score_after,
                target_resolved=target_resolved,
                new_regressions=new_regressions,
                checks_passed=checks_passed,
                checks_failed=checks_failed,
                checks_skipped=checks_skipped,
                test_status=test_status,
                tests_passed=tests_passed,
                verified=verified,
                failure_category=failure_category,
                reason=reason,
            )
            session.add(row)
        else:
            row.sandbox_id = sandbox_id
            row.axe_score_before = axe_score_before
            row.axe_score_after = axe_score_after
            row.target_resolved = target_resolved
            row.new_regressions = new_regressions
            row.checks_passed = checks_passed
            row.checks_failed = checks_failed
            row.checks_skipped = checks_skipped
            row.test_status = test_status
            row.tests_passed = tests_passed
            row.verified = verified
            row.failure_category = failure_category
            row.reason = reason
        await session.commit()
        await session.refresh(row)
        return row


async def save_bundle_approval(
    scan_id: str,
    bundle_hash: str,
    source_commit_sha: Optional[str],
    selected_attempt_ids: List[str],
    bundle_verified: bool,
    bundle_verification_error: Optional[str] = None,
    approved_by: Optional[str] = None,
    approved_at: Optional[datetime] = None,
    pr_url: Optional[str] = None,
    pr_number: Optional[int] = None,
) -> BundleApprovalRow:
    """Upsert bundle verification and human approval state."""
    await init_db()
    pk = f"{scan_id}:{bundle_hash[:16]}"
    async with async_session_factory() as session:
        row = await session.get(BundleApprovalRow, pk)
        if row is None:
            row = BundleApprovalRow(
                id=pk,
                scan_id=scan_id,
                source_commit_sha=source_commit_sha,
                selected_attempt_ids=selected_attempt_ids,
                bundle_hash=bundle_hash,
                bundle_verified=bundle_verified,
                bundle_verification_error=bundle_verification_error,
                approved_by=approved_by,
                approved_at=approved_at,
                pr_url=pr_url,
                pr_number=pr_number,
            )
            session.add(row)
        else:
            row.bundle_verified = bundle_verified
            row.bundle_verification_error = bundle_verification_error
            if approved_by is not None:
                row.approved_by = approved_by
            if approved_at is not None:
                row.approved_at = approved_at
            if pr_url is not None:
                row.pr_url = pr_url
            if pr_number is not None:
                row.pr_number = pr_number
        await session.commit()
        await session.refresh(row)
        return row
