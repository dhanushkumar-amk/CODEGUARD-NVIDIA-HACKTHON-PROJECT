"""SQLAlchemy ORM models for durable CodeGuard V2 scan orchestration."""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.engine import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ScanRow(Base):
    __tablename__ = "scans"

    scan_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repo_url: Mapped[str] = mapped_column(String(512), nullable=False)
    branch: Mapped[str] = mapped_column(String(128), default="main")
    source_commit_sha: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    repo_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="queued")
    current_stage: Mapped[str] = mapped_column(String(32), default="init")
    completed_stages: Mapped[List[str]] = mapped_column(JSON, default=list)
    scannable_files: Mapped[List[str]] = mapped_column(JSON, default=list)
    scan_batch: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list)
    baseline_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    baseline_violations: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list)
    overall_score_after: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ultra_calls_used: Mapped[int] = mapped_column(Integer, default=0)
    ultra_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    fast_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    revisions_used: Mapped[int] = mapped_column(Integer, default=0)
    executive_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    findings: Mapped[List["FindingRow"]] = relationship(
        back_populates="scan", cascade="all, delete-orphan"
    )
    patch_attempts: Mapped[List["PatchAttemptRow"]] = relationship(
        back_populates="scan", cascade="all, delete-orphan"
    )
    verification_results: Mapped[List["VerificationResultRow"]] = relationship(
        back_populates="scan", cascade="all, delete-orphan"
    )
    bundle_approvals: Mapped[List["BundleApprovalRow"]] = relationship(
        back_populates="scan", cascade="all, delete-orphan"
    )


class FindingRow(Base):
    __tablename__ = "findings"

    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    scan_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("scans.scan_id", ondelete="CASCADE"), index=True
    )
    violation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    file: Mapped[str] = mapped_column(String(512), nullable=False)
    line: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    rule_id: Mapped[str] = mapped_column(String(128), nullable=False)
    wcag_criterion: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    severity: Mapped[str] = mapped_column(String(32), default="medium")
    category: Mapped[str] = mapped_column(String(64), default="OTHER")
    description: Mapped[str] = mapped_column(Text, default="")
    context_snippet: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    selector: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    severity_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    priority_rank: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    repair_brief: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    plain_explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    scan: Mapped["ScanRow"] = relationship(back_populates="findings")
    patch_attempts: Mapped[List["PatchAttemptRow"]] = relationship(
        back_populates="finding", cascade="all, delete-orphan"
    )


class PatchAttemptRow(Base):
    __tablename__ = "patch_attempts"

    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    scan_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("scans.scan_id", ondelete="CASCADE"), index=True
    )
    finding_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("findings.id", ondelete="CASCADE"), index=True
    )
    violation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, default=1)
    source_commit_sha: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    file: Mapped[str] = mapped_column(String(512), default="")
    line_start: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    line_end: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    original_lines: Mapped[str] = mapped_column(Text, default="")
    fixed_lines: Mapped[str] = mapped_column(Text, default="")
    diff: Mapped[str] = mapped_column(Text, default="")
    explanation: Mapped[str] = mapped_column(Text, default="")
    failure_category: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    failure_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="proposed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    scan: Mapped["ScanRow"] = relationship(back_populates="patch_attempts")
    finding: Mapped["FindingRow"] = relationship(back_populates="patch_attempts")
    verification: Mapped[Optional["VerificationResultRow"]] = relationship(
        back_populates="patch_attempt", uselist=False, cascade="all, delete-orphan"
    )


class VerificationResultRow(Base):
    __tablename__ = "verification_results"

    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    scan_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("scans.scan_id", ondelete="CASCADE"), index=True
    )
    patch_attempt_id: Mapped[str] = mapped_column(
        String(160), ForeignKey("patch_attempts.id", ondelete="CASCADE"), index=True
    )
    fix_id: Mapped[str] = mapped_column(String(64), nullable=False)
    violation_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    sandbox_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    axe_score_before: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    axe_score_after: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    target_resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    new_regressions: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list)
    checks_passed: Mapped[List[str]] = mapped_column(JSON, default=list)
    checks_failed: Mapped[List[str]] = mapped_column(JSON, default=list)
    checks_skipped: Mapped[List[str]] = mapped_column(JSON, default=list)
    test_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    tests_passed: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    failure_category: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    scan: Mapped["ScanRow"] = relationship(back_populates="verification_results")
    patch_attempt: Mapped["PatchAttemptRow"] = relationship(back_populates="verification")


class BundleApprovalRow(Base):
    __tablename__ = "bundle_approvals"

    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    scan_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("scans.scan_id", ondelete="CASCADE"), index=True
    )
    source_commit_sha: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    selected_attempt_ids: Mapped[List[str]] = mapped_column(JSON, default=list)
    bundle_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    bundle_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    bundle_verification_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    approved_by: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    pr_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    pr_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    scan: Mapped["ScanRow"] = relationship(back_populates="bundle_approvals")
