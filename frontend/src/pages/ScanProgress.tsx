import React, { useEffect } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import {
  CheckCircle2,
  Loader2,
  ArrowRight,
  Shield,
  Wifi,
  WifiOff,
  AlertTriangle,
  RotateCcw,
  Home as HomeIcon,
  DollarSign,
} from 'lucide-react';
import { useScanProgress } from '../hooks/useScanProgress';
import { RepairAttempts } from '../components/RepairAttempts';
import { LiveCounter } from '../components/LiveCounter';
import { HarnessedLoopAnimation } from '../components/HarnessedLoopAnimation';
import { Button } from '../components/Button';
import { Badge } from '../components/Badge';
import { getStageDisplayLabel } from '../constants/stageLabels';

export const ScanProgress: React.FC = () => {
  const { scanId } = useParams<{ scanId: string }>();
  const navigate = useNavigate();

  const {
    stage,
    progress,
    message,
    data,
    violationsCount,
    currentCost,
    isConnected,
    isReconnecting,
    isCompleted,
    error,
    history,
    retryConnection,
  } = useScanProgress(scanId);

  // Auto-navigate to report page 1.8s after completion to allow users to see 100% state
  useEffect(() => {
    if (isCompleted && scanId) {
      const timer = setTimeout(() => {
        navigate(`/report/${scanId}`);
      }, 1800);
      return () => clearTimeout(timer);
    }
  }, [isCompleted, scanId, navigate]);

  const attempts = history.flatMap(({ data }) =>
    data?.repair_attempt ? [data.repair_attempt] : []
  ).reverse();
  const displayStageTitle = getStageDisplayLabel(stage);
  const isLlmActive =
    stage === 'diagnosing' ||
    stage === 'explaining' ||
    stage === 'generating_fixes' ||
    stage === 'fixing';

  return (
    <div className="w-full max-w-[1060px] mx-auto flex flex-col gap-5 py-4 text-left">
      {/* Minimal Header with single-line live stage telemetry */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-4 border-b border-line">
        <div className="min-w-0">
          <div className="flex items-center gap-2 mb-1.5 flex-wrap">
            <span className="text-[11px] font-mono uppercase tracking-[0.08em] text-muted">
              Autonomous remediation loop
            </span>
            <Badge
              variant={isConnected ? 'fixed_and_verified' : isReconnecting ? 'fixed_not_verified' : 'fix_failed'}
              size="sm"
            >
              {isConnected ? (
                <span className="flex items-center gap-1 font-mono text-[10px] tracking-wider uppercase">
                  <Wifi size={11} /> Live stream connected
                </span>
              ) : isReconnecting ? (
                <span className="flex items-center gap-1 font-mono text-[10px] tracking-wider uppercase">
                  <Loader2 size={11} className="animate-spin" /> Reconnecting...
                </span>
              ) : (
                <span className="flex items-center gap-1 font-mono text-[10px] tracking-wider uppercase">
                  <WifiOff size={11} /> Disconnected
                </span>
              )}
            </Badge>
          </div>

          <h1 className="text-xl sm:text-2xl font-bold font-sans text-ink flex items-center gap-2">
            <Shield className="text-primary shrink-0" size={20} />
            <span>Accessibility audit</span>
            <span className="font-mono text-primary text-base sm:text-xl font-medium truncate max-w-xs sm:max-w-md">
              {scanId}
            </span>
          </h1>

          {/* Inline single-line stage status (no heavy progress box) */}
          <div className="mt-2 flex items-center gap-2 flex-wrap text-xs">
            {isCompleted ? (
              <CheckCircle2 size={14} className="text-emerald shrink-0" />
            ) : (
              <Loader2 size={14} className="animate-spin text-primary shrink-0" />
            )}
            <span
              data-testid="active-stage-label"
              className="font-semibold text-ink"
            >
              {displayStageTitle}
            </span>
            {isLlmActive && (
              <span className="inline-flex items-center px-1.5 py-0.5 rounded-[4px] text-[10px] font-mono uppercase tracking-[0.08em] font-medium bg-primary/10 text-primary border border-primary/20">
                Nemotron
              </span>
            )}
            <span className="text-line">&bull;</span>
            <span
              data-testid="live-stage-message"
              className="font-mono text-muted truncate max-w-xl"
            >
              {message}
            </span>
            <span
              data-testid="progress-percentage"
              className="px-2 py-0.5 rounded-full border border-primary/25 bg-primary/10 text-primary font-mono text-[10px] font-semibold"
            >
              {Math.min(100, Math.max(0, progress))}%
            </span>
          </div>
        </div>

        {/* Live Counters + Completion Action */}
        <div className="flex items-center gap-2 flex-wrap shrink-0">
          <LiveCounter
            value={violationsCount}
            label="VIOLATIONS"
            pulseDot={violationsCount > 0}
            icon={<AlertTriangle size={13} className="text-coral" />}
            testId="violations-counter"
          />
          {currentCost > 0 && (
            <LiveCounter
              value={currentCost}
              label="MODEL SPEND"
              prefix="$"
              decimals={4}
              icon={<DollarSign size={13} className="text-primary" />}
              testId="cost-counter"
            />
          )}
          {isCompleted && (
            <Link to={`/report/${scanId}`}>
              <Button
                variant="primary"
                size="sm"
                rightIcon={<ArrowRight size={14} />}
              >
                View audit report
              </Button>
            </Link>
          )}
        </div>
      </div>

      {/* Interrupted state callout */}
      {error && (
        <div
          data-testid="scan-error-alert"
          className="rounded-[10px] p-4 bg-coral/10 border border-coral/25 flex flex-col sm:flex-row sm:items-center justify-between gap-4 text-coral"
        >
          <div className="flex items-center gap-2.5">
            <AlertTriangle size={18} className="shrink-0 text-coral" />
            <div>
              <div className="text-xs font-semibold">
                Audit execution interrupted
              </div>
              <div className="text-xs text-ink/80 mt-0.5">{error}</div>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <Button
              variant="outline"
              size="sm"
              onClick={retryConnection}
              leftIcon={<RotateCcw size={13} />}
            >
              Retry Stream
            </Button>
            <Link to="/">
              <Button
                variant="secondary"
                size="sm"
                leftIcon={<HomeIcon size={13} />}
              >
                Try Again
              </Button>
            </Link>
          </div>
        </div>
      )}

      {/* Software Factory Live Visualization */}
      <HarnessedLoopAnimation
        liveMode
        stage={stage}
        progress={progress}
        violationsCount={violationsCount}
        isCompleted={isCompleted}
        data={data}
        history={history}
      />

      <RepairAttempts attempts={attempts} />

      {/* Real-time Event Feed - Flat hairline borders */}
      <div className="rounded-[12px] border border-line bg-paper p-4 sm:p-5">
        <div className="flex items-center justify-between pb-2.5 border-b border-line mb-3">
          <div className="text-[11px] font-mono uppercase tracking-[0.08em] text-ink font-semibold flex items-center gap-2">
            <span className="w-1.5 h-1.5 rounded-full bg-primary" />
            Live event feed
          </div>
          <span className="text-[11px] font-mono text-muted">
            {history.length} events logged
          </span>
        </div>

        <div className="flex flex-col max-h-56 overflow-y-auto divide-y divide-line">
          {history.length === 0 ? (
            <div className="text-xs text-muted italic py-3 text-center">
              Waiting for initial pipeline orchestrator event...
            </div>
          ) : (
            [...history].reverse().map((item, idx) => (
              <div
                key={idx}
                className="flex items-start gap-2.5 py-2 text-xs"
              >
                <div className="mt-0.5">
                  {item.stage === 'complete' || item.stage === 'completed' ? (
                    <CheckCircle2 size={13} className="text-emerald shrink-0" />
                  ) : (
                    <span className="w-1.5 h-1.5 rounded-full bg-muted inline-block mt-1" />
                  )}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-medium text-ink">
                      {item.stage} ({item.progress}%)
                    </span>
                    {item.timestamp && (
                      <span className="text-xs text-muted font-mono">
                        {new Date(item.timestamp).toLocaleTimeString()}
                      </span>
                    )}
                  </div>
                  <p className="text-muted text-xs mt-0.5 font-mono">{item.message}</p>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
