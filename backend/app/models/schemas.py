"""
CodeGuard Core Pydantic Schemas.
Implements data contracts for violations, remediation patches, sandbox verifications,
audit reports, scan requests, and WebSocket progress messages.
"""
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ViolationSeverity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    SERIOUS = "serious"
    MEDIUM = "medium"
    MODERATE = "moderate"
    LOW = "low"
    MINOR = "minor"


class ViolationCategory(str, Enum):
    MISSING_ALT_TEXT = "MISSING_ALT_TEXT"
    UNLABELED_FORM_FIELD = "UNLABELED_FORM_FIELD"
    NON_INTERACTIVE_CLICK = "NON_INTERACTIVE_CLICK"
    EMPTY_LINK_OR_BUTTON = "EMPTY_LINK_OR_BUTTON"
    LOW_CONTRAST = "LOW_CONTRAST"
    HEADING_ORDER = "HEADING_ORDER"
    MISSING_LANDMARK = "MISSING_LANDMARK"
    KEYBOARD_TRAP = "KEYBOARD_TRAP"
    MISSING_LANG = "MISSING_LANG"
    ARIA_MISUSE = "ARIA_MISUSE"
    FOCUS_MANAGEMENT = "FOCUS_MANAGEMENT"
    OTHER = "OTHER"


class FailureCategory(str, Enum):
    PATCH_APPLY_FAILED = "PATCH_APPLY_FAILED"
    SYNTAX_OR_BUILD_ERROR = "SYNTAX_OR_BUILD_ERROR"
    TARGET_VIOLATION_PERSISTS = "TARGET_VIOLATION_PERSISTS"
    NEW_REGRESSION_INTRODUCED = "NEW_REGRESSION_INTRODUCED"
    TEST_SUITE_FAILED = "TEST_SUITE_FAILED"
    SANDBOX_UNAVAILABLE = "SANDBOX_UNAVAILABLE"


class RepairBrief(BaseModel):
    """Typed brief produced by the Diagnosis Agent for the Repair Agent."""
    finding_id: str = Field(description="Violation/finding identifier (e.g. 'viol_01')")
    file: str = Field(description="Relative path to target file")
    line_start: Optional[int] = Field(default=None, description="Start line of target element")
    line_end: Optional[int] = Field(default=None, description="End line of target element")
    wcag_criterion: Optional[str] = Field(default=None, description="WCAG 2.2 criterion")
    root_cause: str = Field(description="Technical root cause of the defect")
    affected_element: str = Field(description="Target element or selector")
    user_impact: str = Field(description="Impact on assistive technology users")
    fix_strategy: str = Field(description="Recommended remediation approach")
    grounding_sources: List["GroundingSource"] = Field(default_factory=list)
    constraints: List[str] = Field(
        default_factory=lambda: [
            "Make only the minimal change required",
            "Preserve existing functionality, styles, and event handlers",
        ]
    )


class PatchCandidate(BaseModel):
    """Scoped patch candidate produced by the Repair Agent."""
    finding_id: str
    attempt_number: int = Field(default=1, ge=1)
    file: str = Field(default="")
    line_start: Optional[int] = Field(default=None)
    line_end: Optional[int] = Field(default=None)
    original_lines: str = Field(default="")
    fixed_lines: str = Field(default="")
    diff: str = Field(default="")
    explanation_of_change: str = Field(default="")
    failure_category: Optional[FailureCategory] = Field(default=None)
    failure_reason: Optional[str] = Field(default=None)
    status: str = Field(default="proposed")


class PipelineStage(str, Enum):
    INIT = "init"
    CLONING = "cloning"
    PREPARING = "preparing"
    SCANNING = "scanning"
    GROUNDING = "grounding"
    DIAGNOSING = "diagnosing"
    EXPLAINING = "explaining"
    FIXING = "fixing"
    PREPARING_SANDBOX = "preparing_sandbox"
    APPLYING_FIX = "applying_fix"
    TESTING_ACCESSIBILITY = "testing_accessibility"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    ERROR = "error"


class Violation(BaseModel):
    """Represents an identified accessibility violation."""
    id: str = Field(description="Unique violation identifier (e.g. 'viol_01')")
    file: str = Field(description="Relative repository path to the file")
    line: Optional[int] = Field(default=None, description="Line number of defect")
    type: str = Field(description="WCAG violation rule (e.g. 'color-contrast', 'image-alt')")
    severity: str = Field(default="serious", description="Severity: critical, high, medium, low (or legacy serious/moderate/minor)")
    description: str = Field(description="Human-readable description of defect")
    selector: Optional[str] = Field(default=None, description="DOM or JSX element selector")
    context_snippet: Optional[str] = Field(default=None, description="Offending code snippet")
    source: str = Field(default="rule", description="Detection source: 'rule' or 'llm'")
    wcag_criterion: Optional[str] = Field(default=None, description="WCAG 2.2 Success Criterion (e.g. '1.1.1 Non-text Content')")
    category: ViolationCategory = Field(default=ViolationCategory.OTHER, description="Normalized violation category taxonomy")
    severity_score: Optional[int] = Field(default=None, description="Normalized severity score (1-10), source of truth")
    priority_rank: Optional[int] = Field(default=None, description="Priority rank (1 = highest priority)")


class GroundingSource(BaseModel):
    """Source reference for live web-grounded WCAG guidance."""
    title: str = Field(description="Title of the guidance article or official WCAG document")
    url: str = Field(description="URL to the official WCAG/accessibility guideline")
    snippet: Optional[str] = Field(default="", description="Relevant excerpt or code snippet from the source")


class GuidanceBundle(BaseModel):
    """Bundle of retrieved grounding sources for a violation category."""
    category: ViolationCategory = Field(description="Violation category")
    sources: List[GroundingSource] = Field(default_factory=list, description="Top retrieved guidance sources")
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Timestamp retrieved")


class DiagnosedViolation(Violation):
    """Represents an identified accessibility violation enriched with deep root-cause diagnosis."""
    root_cause: str = Field(description="Plain-English technical explanation of why the defect exists")
    affected_element: str = Field(description="HTML tag, JSX selector, or component affected")
    user_impact: str = Field(description="Plain-English explanation of affected assistive technology users and friction")
    fix_strategy: str = Field(description="Strategic architectural recommendation to resolve the violation")
    confidence: str = Field(default="high", description="Diagnosis confidence level: 'high', 'medium', or 'low'")
    diagnosis_source: str = Field(default="llm", description="Source of diagnosis: 'llm' or 'template'")
    plain_explanation: str = Field(default="", description="Friendly, non-technical plain English explanation for stakeholders")
    grounded: bool = Field(default=False, description="Whether diagnosis was grounded with live WCAG documentation")
    grounding_sources: List[GroundingSource] = Field(default_factory=list, description="Grounding reference sources used")


class ProposedFix(BaseModel):
    """Represents an AI-generated remediation patch."""
    fix_id: str = Field(default="", description="Unique identifier for the fix")
    violation_id: str = Field(description="Referenced violation identifier")
    file: str = Field(default="", description="Relative path to the modified file")
    line_start: Optional[int] = Field(default=None, description="Start line of the modified code block (1-indexed)")
    line_end: Optional[int] = Field(default=None, description="End line of the modified code block (1-indexed)")
    original_lines: str = Field(default="", description="Original code block before patch")
    fixed_lines: str = Field(default="", description="Remediated code block after patch")
    diff: str = Field(default="", description="Unified git diff string")
    explanation_of_change: str = Field(default="", description="Detailed explanation of how the fix resolves the violation")
    confidence: str = Field(default="high", description="Fix confidence level: 'high', 'medium', or 'low'")
    status: str = Field(default="proposed", description="Fix status: 'proposed' or 'failed'")
    failure_reason: Optional[str] = Field(default=None, description="Detailed reason if fix generation or validation failed")
    grounded: bool = Field(default=False, description="Whether fix was synthesized using live WCAG guidance")
    grounding_sources: List[GroundingSource] = Field(default_factory=list, description="Grounding reference sources used")
    # Backward compatibility aliases
    explanation: Optional[str] = Field(default="", description="Legacy explanation field")
    original_code: Optional[str] = Field(default=None, description="Legacy original code alias")
    remediated_code: Optional[str] = Field(default=None, description="Legacy remediated code alias")

    def model_post_init(self, __context: Any) -> None:
        if not self.explanation and self.explanation_of_change:
            self.explanation = self.explanation_of_change
        elif not self.explanation_of_change and self.explanation:
            self.explanation_of_change = self.explanation
        if not self.original_code and self.original_lines:
            self.original_code = self.original_lines
        if not self.remediated_code and self.fixed_lines:
            self.remediated_code = self.fixed_lines


class RepairAttempt(BaseModel):
    number: int
    outcome: str
    reason: Optional[str] = None


class VerificationResult(BaseModel):
    """Outcome of sandbox verification using axe-core and project test suite."""
    fix_id: str = Field(description="Identifier of the tested fix")
    violation_id: Optional[str] = Field(default=None, description="Identifier of the tested violation")
    axe_score_before: Optional[float] = Field(default=None, description="Axe score before fix (0-100)")
    axe_score_after: Optional[float] = Field(default=None, description="Axe score after fix (0-100)")
    violation_still_present: Optional[bool] = Field(default=False, description="Whether targeted defect still appears in axe-core audit")
    tests_passed: Optional[bool] = Field(default=None, description="Whether project test suite passed (None if no test suite configured)")
    test_status: Optional[str] = Field(default=None, description="Status string: 'passed', 'failed', 'timeout', 'no_tests_found', 'error'")
    verified: bool = Field(description="Whether fix is verified clean with improved accessibility score and no test regressions")
    reason: Optional[str] = Field(default=None, description="Detailed explanation if verification failed or was skipped")
    violations_resolved: bool = Field(default=True, description="Whether targeted defect was resolved")
    sandbox_id: Optional[str] = Field(default=None, description="Nebius sandbox container ID")
    attempts: List[RepairAttempt] = Field(default_factory=list)
    sandbox_logs: Optional[str] = Field(default=None, description="Execution logs from sandbox")


class TestRunResult(BaseModel):
    """Result of running regression tests in an isolated sandbox."""
    __test__ = False  # Prevent pytest from treating this model as a test suite
    status: str = Field(description="Test run status: 'passed', 'failed', 'timeout', 'no_tests_found', 'error'")
    passed: Optional[bool] = Field(default=None, description="Whether all tests passed (None if skipped, timed out, or no tests)")
    passed_count: Optional[int] = Field(default=None, description="Number of passed tests extracted from runner output")
    failed_count: Optional[int] = Field(default=None, description="Number of failed tests extracted from runner output")
    raw_output: str = Field(default="", description="Captured stdout and stderr from test execution")
    duration_seconds: float = Field(default=0.0, description="Total test execution duration in seconds")


class UnifiedViolationRecord(BaseModel):
    """Unified record linking a detected violation, its remediation fix, sandbox verification, and final status."""
    violation: DiagnosedViolation = Field(description="Diagnosed accessibility violation with root-cause and user impact")
    fix: Optional[ProposedFix] = Field(default=None, description="Synthesized remediation patch if attempted")
    verification: Optional[VerificationResult] = Field(default=None, description="Sandbox verification result if tested")
    final_status: str = Field(
        description="Unified status: 'fixed_and_verified', 'fixed_not_verified', 'fix_failed', 'detected_only', 'verification_skipped'"
    )


class CostBreakdown(BaseModel):
    """Cost breakdown for LLM inference and web grounding during scan and remediation."""
    fast_cost: float = Field(default=0.0, description="Cost in USD for Nemotron Fast calls")
    ultra_cost: float = Field(default=0.0, description="Cost in USD for Nemotron Ultra calls")
    total_cost: float = Field(default=0.0, description="Total cost in USD")
    tavily_searches: int = Field(default=0, description="Total Tavily grounding web searches performed")
    tavily_sources_count: int = Field(default=0, description="Total grounding references utilized")


class ScoreImprovement(BaseModel):
    """Compliance score delta and points gained."""
    score_before: Optional[float] = Field(default=None, description="Baseline accessibility score (0-100)")
    score_after: Optional[float] = Field(default=None, description="Post-remediation accessibility score (0-100)")
    improvement_points: Optional[float] = Field(default=None, description="Absolute percentage points improved")


class AttemptHistoryItem(BaseModel):
    """Persisted patch attempt + verification evidence for a finding."""
    attempt_id: str
    violation_id: str
    attempt_number: int
    source_commit_sha: Optional[str] = None
    file: str = ""
    diff: str = ""
    explanation: str = ""
    status: str = "proposed"
    failure_category: Optional[str] = None
    failure_reason: Optional[str] = None
    verified: Optional[bool] = None
    axe_score_before: Optional[float] = None
    axe_score_after: Optional[float] = None
    checks_passed: List[str] = Field(default_factory=list)
    checks_failed: List[str] = Field(default_factory=list)
    checks_skipped: List[str] = Field(default_factory=list)


class BundleVerifyRequest(BaseModel):
    attempt_ids: List[str] = Field(description="Selected patch attempt or fix IDs to verify together")


class BundleVerifyResponse(BaseModel):
    scan_id: str
    bundle_hash: str
    source_commit_sha: Optional[str] = None
    bundle_verified: bool
    axe_score_after: Optional[float] = None
    conflicts: List[str] = Field(default_factory=list)
    error: Optional[str] = None


class BundleApproveRequest(BaseModel):
    bundle_hash: str
    source_commit_sha: Optional[str] = None
    confirmed: bool = True
    approved_by: Optional[str] = "reviewer"


class BundleApproveResponse(BaseModel):
    scan_id: str
    bundle_hash: str
    source_commit_sha: Optional[str] = None
    approved: bool
    approved_at: datetime


class ScanReport(BaseModel):
    """Comprehensive accessibility audit and verification report."""
    scan_id: str = Field(description="Unique scan job identifier")
    repo_url: str = Field(description="Repository URL that was audited")
    branch: str = Field(default="main", description="Git branch audited")
    source_commit_sha: Optional[str] = Field(default=None, description="Pinned source commit SHA")
    violations: List[Violation] = Field(default_factory=list, description="List of detected violations (backward compat)")
    fixes: List[ProposedFix] = Field(default_factory=list, description="List of synthesized fixes (backward compat)")
    verification_results: List[VerificationResult] = Field(
        default_factory=list, description="List of sandbox verification results (backward compat)"
    )
    unified_records: List[UnifiedViolationRecord] = Field(
        default_factory=list, description="Unified violation-fix-verification records"
    )
    attempt_history: Dict[str, List[AttemptHistoryItem]] = Field(
        default_factory=dict, description="Per-violation patch attempt and verification history"
    )
    overall_score_before: Optional[float] = Field(default=None, description="Baseline repository accessibility score (0-100, None if sandbox unavailable)")
    overall_score_after: Optional[float] = Field(default=None, description="Post-remediation accessibility score (0-100, None if sandbox unavailable)")
    overall_improvement: Optional[ScoreImprovement] = Field(
        default=None, description="Score delta and points gained"
    )
    summary: Optional[Dict[str, Any]] = Field(default=None, description="Detailed taxonomy and final status summary statistics")
    executive_summary: Optional[str] = Field(default=None, description="High-level natural language executive summary for stakeholders")
    cost_breakdown: Optional[CostBreakdown] = Field(default=None, description="LLM token spend breakdown")
    total_duration_seconds: float = Field(default=0.0, description="Total elapsed seconds for the complete audit pipeline")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Completion timestamp")
    status: str = Field(default="completed", description="Scan execution status")


class ScanRequest(BaseModel):
    """Request payload to initiate a new repository scan."""
    repo_url: str = Field(description="URL of the remote Git repository")
    branch: Optional[str] = Field(default="main", description="Git branch to clone and audit")


class ScanStartResponse(BaseModel):
    """Response returned upon successfully enqueuing a scan."""
    scan_id: str = Field(description="Unique identifier for the initiated scan")
    status: str = Field(default="queued", description="Initial scan status")
    message: str = Field(default="Scan initiated successfully", description="Status message")
    repo_url: Optional[str] = Field(default=None, description="Cloned repository URL")
    branch: Optional[str] = Field(default=None, description="Cloned branch")
    file_count: Optional[int] = Field(default=None, description="Number of discovered frontend UI files")
    framework: Optional[str] = Field(default=None, description="Detected frontend framework (e.g. React, Next.js, Vue)")
    scannable_files: Optional[List[str]] = Field(default=None, description="List of scannable UI file paths")
    batch_count: Optional[int] = Field(default=None, description="Number of extracted code chunks ready for LLM scanning")


class WebSocketMessage(BaseModel):
    """Schema for messages streamed over the WebSocket progress endpoint."""
    stage: str = Field(description="Current pipeline stage (init, cloning, scanning, fixing, verifying, completed, error)")
    progress: int = Field(ge=0, le=100, description="Progress percentage (0-100)")
    message: str = Field(description="Status message for user display")
    data: Optional[Dict[str, Any]] = Field(default=None, description="Optional payload data")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Timestamp of the event")
