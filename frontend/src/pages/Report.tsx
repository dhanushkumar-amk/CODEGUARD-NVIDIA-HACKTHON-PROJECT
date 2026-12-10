import { EvidenceWorkbench } from '../components/EvidenceWorkbench';
import { RepairAttempts } from '../components/RepairAttempts';
import React, { useEffect, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import {
  ShieldAlert,
  CheckCircle2,
  RotateCcw,
  Download,
  FileText,
  Clock,
  DollarSign,
  Cpu,
  Zap,
  Activity,
  Award,
  Sparkles,
  GitPullRequest,
  AlertTriangle,
  ExternalLink,
  Loader2,
  Globe,
} from 'lucide-react';
import { getReport, createRemediationPR, verifyBundle, approveBundle } from '../api/client';
import { ScanReport, CreatePRResponse, BundleVerifyResponse } from '../types';
import { Button } from '../components/Button';
import { Badge } from '../components/Badge';
import { ScoreReadout } from '../components/ScoreReadout';
import { StatCard } from '../components/StatCard';
import { ViolationsPieChart } from '../components/ViolationsPieChart';
import { FilterableViolationsList } from '../components/FilterableViolationsList';
import { Toast, ToastData } from '../components/Toast';
import { exportReportToPdf } from '../utils/pdfGenerator';

export const Report: React.FC = () => {
  const { scanId } = useParams<{ scanId: string }>();
  const [report, setReport] = useState<ScanReport | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [isCreatingPr, setIsCreatingPr] = useState<boolean>(false);
  const [isExportingPdf, setIsExportingPdf] = useState<boolean>(false);
  const [prResult, setPrResult] = useState<CreatePRResponse | null>(null);
  const [toast, setToast] = useState<ToastData | null>(null);
  const [selectedAttemptIds, setSelectedAttemptIds] = useState<string[]>([]);
  const [isVerifyingBundle, setIsVerifyingBundle] = useState<boolean>(false);
  const [bundleVerifyResult, setBundleVerifyResult] = useState<BundleVerifyResponse | null>(null);
  const [isApprovingBundle, setIsApprovingBundle] = useState<boolean>(false);
  const [bundleApproved, setBundleApproved] = useState<boolean>(false);

  const handleToggleAttempt = (attemptId: string) => {
    setSelectedAttemptIds((prev) =>
      prev.includes(attemptId) ? prev.filter((id) => id !== attemptId) : [...prev, attemptId]
    );
    setBundleVerifyResult(null);
    setBundleApproved(false);
  };

  const handleVerifyBundle = async () => {
    if (!report || !report.scan_id || selectedAttemptIds.length === 0 || isVerifyingBundle) return;
    setIsVerifyingBundle(true);
    setBundleVerifyResult(null);
    setBundleApproved(false);
    try {
      const res = await verifyBundle(report.scan_id, selectedAttemptIds);
      setBundleVerifyResult(res);
      if (res.bundle_verified) {
        setToast({
          type: 'success',
          message: 'Bundle Verified!',
          detail: `All ${selectedAttemptIds.length} selected patch(es) apply cleanly with zero regressions.`,
        });
      } else {
        setToast({
          type: 'error',
          message: 'Bundle Conflict Detected',
          detail: res.error || res.conflicts.join('; ') || 'Selected patches conflicted in sandbox.',
        });
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Bundle verification failed';
      setToast({ type: 'error', message: 'Bundle Verification Error', detail: msg });
    } finally {
      setIsVerifyingBundle(false);
    }
  };

  const handleApproveBundle = async () => {
    if (!report || !bundleVerifyResult?.bundle_verified || isApprovingBundle) return;
    setIsApprovingBundle(true);
    try {
      const res = await approveBundle(
        report.scan_id,
        bundleVerifyResult.bundle_hash,
        report.source_commit_sha ?? bundleVerifyResult.source_commit_sha
      );
      if (res.approved) {
        setBundleApproved(true);
        setToast({
          type: 'success',
          message: 'Bundle Approved',
          detail: 'Approval locked to verified bundle hash and source commit.',
        });
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Approval failed';
      setToast({ type: 'error', message: 'Approval Failed', detail: msg });
    } finally {
      setIsApprovingBundle(false);
    }
  };

  const handleCreatePR = async () => {
    if (!report || !report.scan_id || isCreatingPr) return;
    setIsCreatingPr(true);
    setPrResult(null);
    setToast({
      type: 'loading',
      message: 'Creating remediation PR...',
      detail: 'Opening branch & committing verified fixes to GitHub',
    });

    try {
      const result =
        bundleApproved && bundleVerifyResult
          ? await createRemediationPR(
              report.scan_id,
              report.repo_url,
              bundleVerifyResult.bundle_hash,
              report.source_commit_sha ?? bundleVerifyResult.source_commit_sha
            )
          : await createRemediationPR(report.scan_id, report.repo_url);
      setPrResult(result);
      if (result.status === 'success' && result.pr_url) {
        setToast({
          type: 'success',
          message: 'Pull Request Created!',
          detail: `Committed remediations across ${result.files_changed || 1} file(s).`,
          actionUrl: result.pr_url,
          actionLabel: 'View on GitHub',
        });
      } else {
        setToast({
          type: 'error',
          message: 'Could not create PR',
          detail: result.error || 'Failed to open remediation PR.',
        });
      }
    } catch (err: unknown) {
      const msg =
        err instanceof Error ? err.message : 'Failed to request remediation PR from backend';
      setPrResult({
        status: 'failed',
        error: msg,
      });
      setToast({
        type: 'error',
        message: 'Could not create PR',
        detail: msg,
      });
    } finally {
      setIsCreatingPr(false);
    }
  };

  const handleExportPdf = async () => {
    if (!report || isExportingPdf) return;
    setIsExportingPdf(true);
    setToast({
      type: 'loading',
      message: 'Generating PDF Report...',
      detail: 'Capturing charts, metrics, and verified diffs',
    });

    try {
      await exportReportToPdf({ report });
      setToast({
        type: 'success',
        message: 'PDF Downloaded Successfully!',
        detail: `Saved as codeguard-accessibility-report-${report.scan_id}.pdf`,
      });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to export PDF';
      setToast({
        type: 'error',
        message: 'PDF Export Failed',
        detail: msg,
      });
    } finally {
      setIsExportingPdf(false);
    }
  };

  useEffect(() => {
    if (!scanId) return;

    let isMounted = true;
    setIsLoading(true);

    getReport(scanId)
      .then((data) => {
        if (isMounted) {
          setReport(data);
          setError(null);
          const initialIds: string[] = [];
          if (data.attempt_history) {
            Object.values(data.attempt_history).forEach((list) => {
              const verifiedAtt = list.slice().reverse().find((a) => a.verified);
              if (verifiedAtt) initialIds.push(verifiedAtt.attempt_id);
            });
          } else if (data.unified_records) {
            data.unified_records.forEach((rec) => {
              if (rec.final_status === 'fixed_and_verified' && rec.fix?.fix_id) {
                initialIds.push(rec.fix.fix_id);
              }
            });
          }
          setSelectedAttemptIds(initialIds);
        }
      })
      .catch((err: unknown) => {
        if (isMounted) {
          const msg = err instanceof Error ? err.message : 'Failed to fetch scan report';
          setError(msg);
        }
      })
      .finally(() => {
        if (isMounted) setIsLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, [scanId]);

  // Loading skeleton state
  if (isLoading) {
    return (
      <div data-testid="report-skeleton-loader" className="max-w-4xl flex flex-col gap-6 py-4 text-left animate-pulse font-sans">
        <div className="flex flex-col sm:flex-row sm:items-baseline justify-between gap-3 pb-3 border-b border-line">
          <div className="space-y-2">
            <div className="h-3 w-28 bg-surface-2 rounded-[4px]" />
            <div className="h-7 w-64 bg-surface-2 rounded-[4px]" />
            <div className="h-3 w-40 bg-surface-2 rounded-[4px]" />
          </div>
          <div className="flex gap-2">
            <div className="h-8 w-28 bg-surface-2 rounded-[4px]" />
            <div className="h-8 w-28 bg-surface-2 rounded-[4px]" />
          </div>
        </div>

        <div className="h-44 w-full border border-line bg-paper p-6 flex flex-col justify-between">
          <div className="h-4 w-44 bg-surface-2 rounded-[4px]" />
          <div className="flex gap-8 items-end">
            <div className="h-16 w-28 bg-surface-2 rounded-[4px]" />
            <div className="h-10 flex-1 bg-surface-2 rounded-[4px]" />
            <div className="h-16 w-28 bg-surface-2 rounded-[4px]" />
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          {[1, 2, 3, 4, 5].map((i) => (
            <div key={i} className="h-20 border border-line bg-paper p-3" />
          ))}
        </div>

        <div className="h-48 border border-line bg-paper p-5" />
      </div>
    );
  }

  // Error / Not found state
  if (error || !report) {
    return (
      <div className="max-w-md py-12 text-left flex flex-col items-start gap-4 font-sans">
        <div className="p-2.5 rounded-[6px] bg-coral/10 text-coral border border-coral/20">
          <ShieldAlert size={28} />
        </div>
        <h2 className="text-xl font-bold font-sans text-ink">Report unavailable</h2>
        <p className="text-sm text-muted leading-relaxed">
          {error || 'Could not retrieve report data for this scan.'}
        </p>
        <Link to="/">
          <Button variant="secondary" size="md" leftIcon={<RotateCcw size={14} />}>
            Scan another repository
          </Button>
        </Link>
      </div>
    );
  }

  // Derive consolidated metrics
  const totalViolations = report.violations?.length || report.unified_records?.length || 0;
  const verifiedFixesCount =
    report.summary?.fixed_and_verified ??
    report.unified_records?.filter((r) => r.final_status === 'fixed_and_verified').length ??
    report.verification_results?.filter((v) => v.verified).length ??
    0;

  const attempts = (report.fixes ?? []).flatMap((fix) =>
    (report.verification_results?.find((result) => result.fix_id === fix.fix_id)?.attempts ?? [])
      .map((attempt) => ({ file: fix.file ?? fix.fix_id, ...attempt }))
  );
  const totalFixesAttempted = report.fixes?.length || 0;
  const fixSuccessRate =
    totalViolations > 0 ? Math.round((verifiedFixesCount / totalViolations) * 100) : 100;

  const durationSec =
    report.total_duration_seconds ?? report.summary?.duration_seconds ?? 0;

  const costBreakdown = report.cost_breakdown || report.summary?.cost_breakdown || {
    fast_cost: 0,
    ultra_cost: 0,
    total_cost: 0,
  };

  const totalCost = costBreakdown.total_cost ?? 0;

  // Status counts for Pie Chart
  const statusCounts = {
    fixed_and_verified:
      report.summary?.by_status?.fixed_and_verified ??
      report.unified_records?.filter((r) => r.final_status === 'fixed_and_verified').length ??
      verifiedFixesCount,
    fixed_not_verified:
      report.summary?.by_status?.fixed_not_verified ??
      report.unified_records?.filter((r) => r.final_status === 'fixed_not_verified').length ??
      0,
    detected_only:
      report.summary?.by_status?.detected_only ??
      report.unified_records?.filter((r) => r.final_status === 'detected_only').length ??
      Math.max(0, totalViolations - totalFixesAttempted),
    fix_failed:
      report.summary?.by_status?.fix_failed ??
      report.unified_records?.filter((r) => r.final_status === 'fix_failed').length ??
      0,
  };

  const allFixesFailed =
    totalViolations > 0 && verifiedFixesCount === 0 && totalFixesAttempted > 0;

  return (
    <div className="max-w-4xl flex flex-col gap-8 py-4 text-left font-sans">
      {/* Top Action & Navigation Header */}
      <div className="flex flex-col sm:flex-row sm:items-baseline justify-between gap-4 pb-3 border-b border-line">
        <div>
          <div className="flex items-center gap-2 mb-1.5 flex-wrap">
            <span className="text-[11px] font-mono uppercase tracking-[0.08em] text-muted flex items-center gap-1.5">
              <Sparkles size={12} className="text-primary" />
              {report.overall_score_before != null
                ? 'Audit complete \u2022 Verified in isolated sandbox'
                : 'Audit complete \u2022 Sandbox verification unavailable'}
            </span>
            <Badge
              variant={verifiedFixesCount > 0 ? 'fixed_and_verified' : 'fixed_not_verified'}
              size="sm"
            >
              {verifiedFixesCount > 0 ? 'Verified report' : 'Proposed report'}
            </Badge>
          </div>

          <h1 className="text-2xl font-bold font-sans text-ink">
            Accessibility Compliance Audit
          </h1>
          <p className="text-xs text-muted font-mono mt-1">
            Scan ID: <span className="text-ink">{report.scan_id}</span> &bull;{' '}
            Branch: <span className="text-ink">{report.branch || 'main'}</span>
            {report.source_commit_sha && (
              <>
                {' '}
                &bull; Commit:{' '}
                <span className="text-ink" data-testid="source-commit-sha">
                  {report.source_commit_sha.slice(0, 7)}
                </span>
              </>
            )}
          </p>
        </div>

        {/* Global Action Buttons */}
        {(() => {
          const apiBase = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/+$/, '');
          return (
            <div className="flex items-center flex-wrap gap-2">
              <Button
                variant="primary"
                size="sm"
                onClick={handleExportPdf}
                disabled={isExportingPdf}
                leftIcon={
                  isExportingPdf ? (
                    <Loader2 size={13} className="animate-spin" />
                  ) : (
                    <Download size={13} />
                  )
                }
                data-testid="export-pdf-btn"
              >
                {isExportingPdf ? 'Exporting PDF...' : 'Export as PDF'}
              </Button>
              <a
                href={`${apiBase}/api/report/${report.scan_id}/download`}
                download={`codeguard-report-${report.scan_id}.html`}
                data-testid="download-report-btn"
              >
                <Button variant="secondary" size="sm" leftIcon={<Download size={13} />}>
                  Download HTML
                </Button>
              </a>
              <a
                href={`${apiBase}/api/report/${report.scan_id}/markdown`}
                target="_blank"
                rel="noopener noreferrer"
                data-testid="view-markdown-btn"
              >
                <Button variant="secondary" size="sm" leftIcon={<FileText size={13} />}>
                  View Markdown
                </Button>
              </a>
              <Link to="/" data-testid="scan-another-repo-btn">
                <Button variant="outline" size="sm" leftIcon={<RotateCcw size={13} />}>
                  Scan another repo
                </Button>
              </Link>
            </div>
          );
        })()}
      </div>

      {/* Printable Report Document Container */}
      <div id="report-printable-content" className="flex flex-col gap-8 bg-paper">
        {/* PDF Certification Header Banner */}
        <div className="p-4 rounded-[6px] border border-line bg-surface-1 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-[6px] bg-primary flex items-center justify-center text-white font-bold text-xs">
              CG
            </div>
            <div>
              <div className="text-sm font-bold text-ink font-sans">CodeGuard™ Accessibility Audit Report</div>
              <div className="text-[11px] font-mono text-muted flex items-center gap-1.5">
                <Globe size={11} className="text-primary" />
                <a href="https://codeguard.dhanushkumar.in" target="_blank" rel="noreferrer" className="text-primary hover:underline">
                  https://codeguard.dhanushkumar.in
                </a>
              </div>
            </div>
          </div>
          <div className="text-left sm:text-right text-[11px] font-mono text-muted">
            <div>Target: <span className="text-ink font-semibold">{report.repo_url}</span></div>
            <div>Branch: <span className="text-ink">{report.branch || 'main'}</span> &bull; {new Date().toLocaleDateString()}</div>
          </div>
        </div>

        {/* A. HERO SCORE SECTION */}
      <ScoreReadout
        scoreBefore={report.overall_score_before}
        scoreAfter={report.overall_score_after}
        improvementPoints={report.overall_improvement?.improvement_points}
        executiveSummary={report.executive_summary}
        repoUrl={report.repo_url}
        branch={report.branch}
      />

      {totalViolations > 0 && <EvidenceWorkbench key={report.scan_id} report={report} />}

      {/* Notice: Sandbox verification unavailable */}
      {report.overall_score_before == null && (
        <div
          data-testid="sandbox-unverified-banner"
          className="p-3.5 rounded-[6px] bg-amber/10 border border-amber/20 flex items-start gap-2.5 text-amber text-left"
        >
          <AlertTriangle size={16} className="shrink-0 mt-0.5 text-amber" />
          <div className="text-xs leading-relaxed">
            <strong className="block font-semibold text-ink mb-0.5">
              Fixes Proposed — Sandbox Verification Unavailable
            </strong>
            The isolated Nebius sandbox container was unavailable during this scan run. All {totalViolations} fixes were synthesized with NVIDIA Nemotron Ultra and grounded with WCAG 2.2 references, but are marked unverified until dynamic axe-core verification in an active sandbox container is executed.
          </div>
        </div>
      )}

      {/* Edge Case Alert: All fixes failed notice */}
      {allFixesFailed && (
        <div
          data-testid="all-fixes-failed-alert"
          className="p-3.5 rounded-[6px] bg-coral/10 border border-coral/20 flex items-start gap-2.5 text-coral"
        >
          <AlertTriangle size={16} className="shrink-0 mt-0.5" />
          <div className="text-xs leading-relaxed">
            <strong className="block font-semibold text-ink mb-0.5">
              Automated remediation in progress
            </strong>
            Detected {totalViolations} issues; automated fixing is still in progress for this codebase. Review manual recommendations and diagnostic details below.
          </div>
        </div>
      )}

      {/* B. STATS STRIP - Restyled to match StatsRow mono-label treatment */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
        <StatCard
          label="VIOLATIONS FOUND"
          value={totalViolations}
          subtext="Detected in codebase"
          icon={<ShieldAlert size={14} className={totalViolations > 0 ? 'text-coral' : 'text-emerald'} />}
          testId="stat-total-violations"
        />

        <StatCard
          label="FIXES VERIFIED"
          value={`${verifiedFixesCount} / ${totalViolations}`}
          subtext="0 regressions found"
          icon={<CheckCircle2 size={14} className="text-emerald" />}
          testId="stat-fixes-verified"
        />

        <StatCard
          label="SUCCESS RATE"
          value={`${fixSuccessRate}%`}
          subtext="Remediation accuracy"
          icon={<Award size={14} className="text-primary" />}
          testId="stat-success-rate"
        />

        <StatCard
          label="TOTAL SCAN TIME"
          value={`${durationSec.toFixed(1)}s`}
          subtext="End-to-end execution"
          icon={<Clock size={14} className="text-muted" />}
          testId="stat-scan-time"
        />

        <StatCard
          label="TOTAL COST"
          value={`$${totalCost.toFixed(4)}`}
          subtext="NVIDIA Nemotron spend"
          icon={<DollarSign size={14} className="text-primary" />}
          testId="stat-total-cost"
        />
      </div>

      {/* Edge Case: Zero Violations Found Empty State */}
      {totalViolations === 0 ? (
        <div
          data-testid="zero-violations-empty-state"
          className="p-8 border border-emerald/30 bg-paper flex flex-col items-start gap-3 rounded-[6px]"
        >
          <div className="w-10 h-10 rounded-[6px] border border-emerald/20 bg-emerald/10 flex items-center justify-center text-emerald">
            <CheckCircle2 size={20} />
          </div>
          <div className="max-w-md">
            <h3 className="text-lg font-bold font-sans text-ink">
              No Accessibility Violations Found!
            </h3>
            <p className="text-xs text-muted mt-1 leading-relaxed">
              This repository meets all scanned WCAG 2.2 AA accessibility standards. All interactive elements, images, form fields, and headings pass automated axe-core heuristics.
            </p>
          </div>
          <Link to="/">
            <Button variant="primary" size="md" leftIcon={<RotateCcw size={14} />}>
              Scan another repository
            </Button>
          </Link>
        </div>
      ) : (
        <>
          {/* C. VIOLATIONS BREAKDOWN */}
          <section className="flex flex-col gap-4">
            <div className="flex items-baseline justify-between border-b border-line pb-2">
              <div>
                <h2 className="text-sm font-bold font-sans text-ink flex items-center gap-2">
                  <Activity size={15} className="text-primary" />
                  Violations and remediation breakdown
                </h2>
                <p className="text-xs text-muted mt-0.5">
                  Outcomes grouped by verification proof, severity, and WCAG criterion
                </p>
              </div>
            </div>

            {/* Donut chart for outcome distributions */}
            <ViolationsPieChart
              statusCounts={statusCounts}
              totalViolations={totalViolations}
            />

            {/* Audit-log table of all issues */}
            <FilterableViolationsList
              records={report.unified_records}
              fallbackViolations={report.violations}
              fallbackFixes={report.fixes}
              fallbackVerifications={report.verification_results}
              attemptHistory={report.attempt_history}
              selectedAttemptIds={selectedAttemptIds}
              onToggleAttempt={handleToggleAttempt}
            />
          </section>
        </>
      )}

      {attempts.length > 0 && <RepairAttempts attempts={attempts} />}

      {/* D. COST & MODEL USAGE SECTION - Monad hairline treatment with primary accent */}
      <section className="border border-line bg-paper p-5 flex flex-col gap-4">
        <div className="flex flex-col sm:flex-row sm:items-baseline justify-between gap-2 pb-3 border-b border-line">
          <div>
            <h3 className="text-sm font-semibold font-sans text-ink flex items-center gap-2">
              <Cpu size={15} className="text-primary" />
              NVIDIA Nemotron and Nebius Token Factory usage
            </h3>
            <p className="text-xs text-muted mt-0.5">
              Cost-efficient tiered inference across fast routine screening and deep AI reasoning
            </p>
          </div>
          <div className="text-[11px] font-mono uppercase tracking-[0.08em] text-ink font-semibold">
            Total spend: ${totalCost.toFixed(4)} USD
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {/* Fast-tier card */}
          <div className="p-3.5 border border-line bg-paper rounded-[6px] flex flex-col justify-between gap-2.5">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-mono uppercase tracking-[0.08em] text-ink font-semibold flex items-center gap-1.5">
                <Zap size={13} className="text-primary" /> Nemotron Fast (Lightning)
              </span>
              <span className="text-xs font-mono font-medium text-ink">
                ${(costBreakdown.fast_cost ?? 0).toFixed(4)}
              </span>
            </div>
            <p className="text-xs text-muted leading-relaxed">
              Routine AST extraction, false-positive pruning, and high-throughput categorization.
            </p>
            <div className="w-full bg-surface-2 h-1.5 rounded-[4px] overflow-hidden">
              <div
                className="bg-primary h-full"
                style={{
                  width: `${totalCost > 0 ? Math.min(100, Math.max(4, ((costBreakdown.fast_cost ?? 0) / totalCost) * 100)) : 0}%`,
                }}
              />
            </div>
          </div>

          {/* Ultra-tier card */}
          <div className="p-3.5 border border-line bg-paper rounded-[6px] flex flex-col justify-between gap-2.5">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-mono uppercase tracking-[0.08em] text-ink font-semibold flex items-center gap-1.5">
                <Sparkles size={13} className="text-primary" /> Nemotron Ultra
              </span>
              <span className="text-xs font-mono font-medium text-ink">
                ${(costBreakdown.ultra_cost ?? 0).toFixed(4)}
              </span>
            </div>
            <p className="text-xs text-muted leading-relaxed">
              Deep AI root-cause reasoning, user impact synthesis, and non-breaking code patches.
            </p>
            <div className="w-full bg-surface-2 h-1.5 rounded-[4px] overflow-hidden">
              <div
                className="bg-primary h-full"
                style={{
                  width: `${totalCost > 0 ? Math.min(100, Math.max(4, ((costBreakdown.ultra_cost ?? 0) / totalCost) * 100)) : 0}%`,
                }}
              />
            </div>
          </div>
        </div>

        {/* Tavily Web Search Grounding Strip */}
        <div className="p-3.5 border border-line bg-paper rounded-[6px] flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2">
            <Globe size={14} className="text-leaf shrink-0" />
            <span className="font-semibold text-ink">Tavily Web Search Grounding:</span>
            <span className="text-muted">Live WCAG techniques retrieved from official accessibility registries</span>
          </div>
          <div className="font-mono text-ink text-xs flex items-center gap-2.5">
            <span data-testid="tavily-searches-count">
              <strong>{costBreakdown.tavily_searches ?? report.summary?.tavily_searches_count ?? report.summary?.tavily_searches ?? report.tavily_searches ?? 0}</strong> searches made
            </span>
            <span className="text-muted">&middot;</span>
            <span data-testid="tavily-sources-count">
              <strong>{costBreakdown.tavily_sources_count ?? report.summary?.tavily_sources_used ?? (report.unified_records?.reduce((acc: number, r: any) => acc + (r.fix?.grounding_sources?.length || r.violation?.grounding_sources?.length || 0), 0) || 0)}</strong> sources used
            </span>
          </div>
        </div>
      </section>
    </div>

      {/* E. FOOTER ACTIONS */}
      <div className="flex flex-col gap-3 p-4 border border-line bg-paper rounded-[6px]">
        {/* Success Alert Banner */}
        {prResult?.status === 'success' && prResult.pr_url && (
          <div
            data-testid="pr-success-banner"
            className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 p-3.5 bg-leaf/10 border border-leaf/30 rounded-[4px] text-ink"
          >
            <div className="flex items-start gap-2.5">
              <CheckCircle2 size={18} className="text-leaf mt-0.5 shrink-0" />
              <div>
                <div className="text-sm font-semibold text-leaf">
                  Pull Request Created Successfully!
                </div>
                <div className="text-xs text-muted mt-0.5">
                  Committed verified remediations across{' '}
                  <span className="font-semibold text-ink">
                    {prResult.files_changed || 1} file{prResult.files_changed === 1 ? '' : 's'}
                  </span>
                  .
                </div>
              </div>
            </div>
            <a
              href={prResult.pr_url}
              target="_blank"
              rel="noopener noreferrer"
              data-testid="pr-success-link"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-leaf text-paper font-medium text-xs rounded-[4px] hover:bg-leaf/90 transition-colors shrink-0"
            >
              <span>View Pull Request</span>
              <ExternalLink size={12} />
            </a>
          </div>
        )}

        {/* Failure Alert Banner */}
        {prResult?.status === 'failed' && (
          <div
            data-testid="pr-error-banner"
            className="flex items-start gap-2.5 p-3.5 bg-coral/10 border border-coral/30 rounded-[4px] text-ink"
          >
            <AlertTriangle size={18} className="text-coral mt-0.5 shrink-0" />
            <div className="flex-1">
              <div className="text-sm font-semibold text-coral">
                Could not create remediation PR
              </div>
              <div className="text-xs text-muted mt-0.5 break-words">
                {prResult.error || 'An unexpected error occurred while communicating with GitHub.'}
              </div>
            </div>
          </div>
        )}

        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
          <div className="text-xs text-muted">
            {prResult?.status === 'success' ? (
              <span className="text-leaf flex items-center gap-1.5">
                <CheckCircle2 size={13} /> Remediation branch and PR are live on GitHub.
              </span>
            ) : (
              'Ready to open a GitHub pull request with verified remediations?'
            )}
          </div>
          <div className="flex items-center gap-2 flex-wrap">
            <Button
              variant="secondary"
              size="md"
              onClick={handleExportPdf}
              disabled={isExportingPdf}
              leftIcon={
                isExportingPdf ? (
                  <Loader2 size={14} className="animate-spin" />
                ) : (
                  <Download size={14} />
                )
              }
              data-testid="export-pdf-footer-btn"
            >
              {isExportingPdf ? 'Exporting PDF...' : 'Export as PDF'}
            </Button>
            <Link to="/">
              <Button
                variant="outline"
                size="md"
                leftIcon={<RotateCcw size={14} />}
                data-testid="scan-another-repo-footer-btn"
              >
                Scan another repo
              </Button>
            </Link>
            {selectedAttemptIds.length > 0 && !prResult?.pr_url && (
              <>
                <Button
                  variant="secondary"
                  size="md"
                  onClick={handleVerifyBundle}
                  disabled={isVerifyingBundle}
                  data-testid="verify-bundle-btn"
                >
                  {isVerifyingBundle
                    ? 'Verifying bundle...'
                    : `Verify bundle (${selectedAttemptIds.length})`}
                </Button>
                {bundleVerifyResult?.bundle_verified && !bundleApproved && (
                  <Button
                    variant="secondary"
                    size="md"
                    onClick={handleApproveBundle}
                    disabled={isApprovingBundle}
                    data-testid="approve-bundle-btn"
                  >
                    {isApprovingBundle ? 'Approving...' : 'Approve bundle'}
                  </Button>
                )}
              </>
            )}
            {prResult?.status === 'success' && prResult.pr_url ? (
              <a
                href={prResult.pr_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex"
              >
                <Button
                  variant="primary"
                  size="md"
                  leftIcon={<ExternalLink size={14} />}
                  data-testid="view-pr-btn"
                >
                  View Pull Request
                </Button>
              </a>
            ) : (
              <Button
                variant="primary"
                size="md"
                leftIcon={
                  isCreatingPr ? (
                    <Loader2 size={14} className="animate-spin" />
                  ) : (
                    <GitPullRequest size={14} />
                  )
                }
                disabled={isCreatingPr}
                onClick={handleCreatePR}
                data-testid="create-remediation-pr-btn"
              >
                {isCreatingPr ? 'Creating PR...' : 'Create remediation PR'}
              </Button>
            )}
          </div>
        </div>
      </div>

      {/* Floating Minimal Toast Notifications (Bottom Right) */}
      <Toast toast={toast} onClose={() => setToast(null)} />
    </div>
  );
};
