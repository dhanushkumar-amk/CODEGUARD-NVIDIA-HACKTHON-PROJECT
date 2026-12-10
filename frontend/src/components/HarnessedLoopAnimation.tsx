import React, { useEffect, useState } from 'react';
import { useReducedMotion } from 'framer-motion';
import { Check, Pause, Play, UserCheck, Users } from 'lucide-react';
import { WebSocketMessage } from '../types';

interface QueueTask {
  id: string;
  label: string;
  status: 'active' | 'queued' | 'done';
}

interface LoopLane {
  id: string;
  title: string;
  sublabel: string;
  stage: 'detect' | 'repair' | 'verify';
  progress: number;
}

export interface HarnessedLoopAnimationProps {
  liveMode?: boolean;
  stage?: string;
  progress?: number;
  violationsCount?: number;
  isCompleted?: boolean;
  data?: Record<string, any> | null;
  history?: WebSocketMessage[];
}

const INITIAL_QUEUE: QueueTask[] = [
  { id: 'viol_01', label: 'viol_01 · image-alt', status: 'active' },
  { id: 'viol_02', label: 'viol_02 · form-label', status: 'queued' },
  { id: 'viol_03', label: 'viol_03 · button-name', status: 'queued' },
  { id: 'viol_04', label: 'viol_04 · contrast', status: 'queued' },
  { id: 'viol_05', label: 'viol_05 · tabindex', status: 'queued' },
];

const INITIAL_LANES: LoopLane[] = [
  { id: 'lane-1', title: 'Header.tsx · audit', sublabel: '1.1.1 alt', stage: 'verify', progress: 84 },
  { id: 'lane-2', title: 'book.html · form-label', sublabel: '3.3.2 labels', stage: 'repair', progress: 56 },
  { id: 'lane-3', title: 'contact.html · aria', sublabel: '4.1.2 name', stage: 'detect', progress: 28 },
];

const THROUGHPUT_BARS = [86, 86, 84, 82, 78, 72, 64, 56, 46, 38, 28, 16];

function resolveLivePhase(stage: string): 1 | 2 | 3 {
  const s = stage.toLowerCase();
  if (s === 'fixing' || s === 'generating_fixes' || s === 'explaining') return 2;
  if (
    s === 'preparing_sandbox' ||
    s === 'applying_fix' ||
    s === 'testing_accessibility' ||
    s === 'verifying' ||
    s === 'complete' ||
    s === 'completed'
  ) {
    return 3;
  }
  return 1;
}

function resolveLaneStage(stage: string): 'detect' | 'repair' | 'verify' {
  const phase = resolveLivePhase(stage);
  if (phase === 2) return 'repair';
  if (phase === 3) return 'verify';
  return 'detect';
}

function formatCompactStageLabel(stage: string): string {
  switch (stage.toLowerCase()) {
    case 'init':
    case 'cloning':
      return 'Cloning repo';
    case 'scanning':
      return 'Scanning AST';
    case 'classifying':
    case 'grounding':
    case 'diagnosing':
      return 'WCAG grounding';
    case 'fixing':
    case 'generating_fixes':
    case 'explaining':
      return 'Nemotron patch';
    case 'preparing_sandbox':
      return 'Sandbox setup';
    case 'applying_fix':
      return 'Applying diff';
    case 'testing_accessibility':
    case 'verifying':
      return 'Running axe';
    case 'complete':
    case 'completed':
      return 'Verified';
    default:
      return stage.replace(/_/g, ' ');
  }
}

export const HarnessedLoopAnimation: React.FC<HarnessedLoopAnimationProps> = ({
  liveMode = false,
  stage = 'init',
  progress = 0,
  violationsCount = 0,
  isCompleted = false,
  data = null,
  history = [],
}) => {
  const prefersReducedMotion = useReducedMotion();
  const [isPaused, setIsPaused] = useState<boolean>(Boolean(prefersReducedMotion));
  const [tick, setTick] = useState<number>(0);
  const [shippedCount, setShippedCount] = useState<number>(19);
  const [lessonsCount, setLessonsCount] = useState<number>(18);
  const [lanes, setLanes] = useState<LoopLane[]>(INITIAL_LANES);
  const [queue, setQueue] = useState<QueueTask[]>(INITIAL_QUEUE);

  useEffect(() => {
    if (isPaused || (liveMode && isCompleted)) return;
    const interval = setInterval(() => {
      setTick((t) => t + 1);
      if (!liveMode) {
        setLanes((prev) =>
          prev.map((lane, idx) => {
            const nextProg = lane.progress + 14 + idx * 3;
            if (nextProg >= 100) {
              return { ...lane, stage: 'detect', progress: 16 + idx * 8 };
            }
            const nextStage: LoopLane['stage'] =
              nextProg < 35 ? 'detect' : nextProg < 70 ? 'repair' : 'verify';
            return { ...lane, stage: nextStage, progress: nextProg };
          })
        );
      }
    }, 900);

    return () => clearInterval(interval);
  }, [isPaused, liveMode, isCompleted]);

  useEffect(() => {
    if (!liveMode && tick > 0 && tick % 4 === 0 && !isPaused) {
      setShippedCount((c) => c + 1);
      setLessonsCount((l) => (l >= 24 ? 18 : l + 1));
      setQueue((prev) => {
        const [first, ...rest] = prev;
        return [...rest, first];
      });
    }
  }, [tick, isPaused, liveMode]);

  const activeStage = liveMode ? resolveLivePhase(stage) : tick % 3 === 0 ? 1 : tick % 3 === 1 ? 2 : 3;
  const liveLaneStage = resolveLaneStage(stage);
  const clampedProg = Math.min(100, Math.max(0, progress));
  const compactStage = formatCompactStageLabel(stage);

  const displayQueue: QueueTask[] = liveMode
    ? [
        {
          id: 'q-1',
          label:
            data?.scanned_chunks != null && data?.total_chunks != null
              ? `Chunks ${data.scanned_chunks}/${data.total_chunks}`
              : compactStage,
          status: activeStage === 1 && !isCompleted ? 'active' : 'done',
        },
        {
          id: 'q-2',
          label: `Issues: ${violationsCount}`,
          status: violationsCount > 0 ? 'done' : 'active',
        },
        {
          id: 'q-3',
          label: data?.latest_violation_id
            ? `Brief: ${data.latest_violation_id}`
            : 'WCAG brief',
          status: activeStage >= 2 || isCompleted ? 'done' : 'queued',
        },
        {
          id: 'q-4',
          label: data?.latest_fix_id
            ? `Diff: ${data.latest_fix_id}`
            : 'Scoped diff',
          status: isCompleted || activeStage > 2 ? 'done' : activeStage === 2 ? 'active' : 'queued',
        },
        {
          id: 'q-5',
          label:
            data?.fixed_and_verified != null
              ? `Verified: ${data.fixed_and_verified}`
              : 'Axe verify',
          status: isCompleted ? 'done' : activeStage === 3 ? 'active' : 'queued',
        },
      ]
    : queue;

  const lane1Prog = isCompleted ? 100 : activeStage > 1 ? 100 : Math.max(18, Math.min(96, clampedProg * 2));
  const lane2Prog = isCompleted
    ? 100
    : activeStage < 2
    ? Math.max(10, Math.min(34, clampedProg))
    : activeStage === 2
    ? Math.max(42, Math.min(95, clampedProg))
    : 100;
  const lane3Prog = isCompleted
    ? 100
    : activeStage < 3
    ? Math.max(8, Math.min(25, clampedProg))
    : Math.max(36, Math.min(98, clampedProg));

  const displayLanes: LoopLane[] = liveMode
    ? [
        {
          id: 'live-1',
          title: 'AST & WCAG Detector',
          sublabel:
            data?.scanned_chunks != null && data?.total_chunks != null
              ? `${data.scanned_chunks}/${data.total_chunks}`
              : compactStage,
          stage: activeStage > 1 || isCompleted ? 'verify' : 'detect',
          progress: lane1Prog,
        },
        {
          id: 'live-2',
          title: 'Nemotron Repair Agent',
          sublabel: data?.latest_fix_id || data?.latest_violation_id || 'WCAG 2.2 AA',
          stage: isCompleted ? 'verify' : liveLaneStage,
          progress: lane2Prog,
        },
        {
          id: 'live-3',
          title: 'Sandbox Axe Verifier',
          sublabel: data?.repair_attempt?.file || 'axe-core',
          stage: isCompleted ? 'verify' : liveLaneStage,
          progress: lane3Prog,
        },
      ]
    : lanes;

  const displayShipped = liveMode ? (data?.fixed_and_verified ?? 0) : shippedCount;
  const displayEvents = liveMode ? history.length : lessonsCount;

  const spinAngle = isPaused ? 0 : (tick * 45) % 360;

  return (
    <section
      data-testid="harnessed-loop-visualization"
      className="w-full text-left font-sans"
    >
      <div
        className="relative rounded-[12px] border border-line bg-paper p-5 sm:p-6 overflow-hidden"
        style={{
          backgroundImage: 'radial-gradient(rgba(128, 105, 255, 0.08) 1px, transparent 1px)',
          backgroundSize: '18px 18px',
        }}
      >
        {/* Top Engineering Ruler + People In Charge */}
        <div className="flex flex-col gap-2 mb-4">
          <div className="flex items-end justify-between gap-4">
            <div className="hidden sm:block text-[10px] font-mono uppercase tracking-[0.08em] text-muted">
              AUTONOMOUS SOFTWARE FACTORY
            </div>
            <div className="flex items-center gap-2.5 ml-auto">
              <div className="text-right leading-tight">
                <div className="text-[10px] font-mono uppercase tracking-[0.08em] text-ink font-semibold">
                  PEOPLE IN CHARGE
                </div>
                <div className="text-[11px] text-muted">own it, set standards</div>
              </div>
              <div className="w-7 h-7 rounded-[6px] border border-primary/30 bg-primary/10 flex items-center justify-center text-primary shrink-0">
                <Users size={14} />
              </div>
            </div>
          </div>

          {/* Horizontal ruler ticks & stage pills */}
          <div className="relative pt-1">
            <div className="hidden sm:block h-px w-full bg-ink/35 mb-2.5" />
            <div className="flex flex-wrap items-center justify-between gap-2 sm:px-6">
              {[
                { num: 1, label: '1 DETECT' },
                { num: 2, label: '2 REPAIR' },
                { num: 3, label: '3 VERIFY' },
              ].map((step) => {
                const active = activeStage === step.num && !isCompleted;
                const done = activeStage > step.num || isCompleted;
                return (
                  <span
                    key={step.num}
                    className={`inline-flex items-center gap-1.5 px-3 py-0.5 rounded-full text-[11px] font-mono uppercase tracking-[0.06em] border whitespace-nowrap transition-colors ${
                      active
                        ? 'border-primary bg-primary/10 text-primary font-semibold'
                        : done
                        ? 'border-emerald/40 bg-paper text-emerald font-medium'
                        : 'border-line bg-paper text-muted'
                    }`}
                  >
                    {done && <Check size={11} strokeWidth={2.5} />}
                    <span>{step.label}</span>
                  </span>
                );
              })}
            </div>
          </div>
        </div>

        {/* Main Factory Frame */}
        <div className="relative rounded-[10px] border border-line bg-paper/95 px-4 py-4 sm:px-5 sm:py-5">
          <div className="flex items-center justify-between mb-3">
            <span className="text-[10px] font-mono uppercase tracking-[0.09em] text-muted font-semibold">
              HARNESSED LOOPS
            </span>
            <span
              data-testid="harnessed-loop-progress"
              className="text-[11px] font-mono text-primary font-semibold"
            >
              {clampedProg}%
            </span>
          </div>

          {/* Desktop 7-Column Factory Flow */}
          <div className="grid grid-cols-1 lg:grid-cols-[176px_26px_1fr_28px_108px_26px_180px] gap-y-4 items-center">
            {/* Column 1: Work Queue */}
            <div className="rounded-[8px] border border-line bg-paper p-2.5">
              <div className="text-[10px] font-mono uppercase tracking-[0.08em] text-muted font-semibold mb-2">
                {liveMode ? 'WORK QUEUE' : 'FINDINGS QUEUE'}
              </div>
              <div className="flex flex-col gap-1.5">
                {displayQueue.map((q) => (
                  <div
                    key={q.id}
                    className={`px-2.5 py-1 rounded-[4px] border text-[11px] font-mono flex items-center justify-between gap-1.5 whitespace-nowrap transition-all ${
                      q.status === 'active'
                        ? 'border-primary bg-primary/10 text-ink font-medium'
                        : q.status === 'done'
                        ? 'border-emerald/35 bg-emerald/5 text-ink'
                        : 'border-line bg-surface-1/50 text-muted'
                    }`}
                  >
                    <span className="truncate">{q.label}</span>
                    {q.status === 'active' && (
                      <span className="w-1.5 h-1.5 rounded-full bg-primary shrink-0 animate-pulse" />
                    )}
                    {q.status === 'done' && (
                      <Check size={10} className="text-emerald shrink-0" />
                    )}
                  </div>
                ))}
              </div>
            </div>

            {/* Connector 1 -> 2 */}
            <div className="hidden lg:flex items-center justify-center h-40">
              <svg viewBox="0 0 26 144" className="w-[26px] h-36 text-ink/30" fill="none">
                <path d="M0 72 C13 72, 13 22, 26 22" stroke="currentColor" strokeWidth="1.25" />
                <path d="M0 72 L26 72" stroke="currentColor" strokeWidth="1.25" />
                <path d="M0 72 C13 72, 13 122, 26 122" stroke="currentColor" strokeWidth="1.25" />
              </svg>
            </div>

            {/* Column 2: 3 Parallel Harnessed Worker Loops */}
            <div className="flex flex-col gap-2.5">
              {displayLanes.map((lane, idx) => {
                const laneComplete = lane.progress >= 100;
                const isSpinning = !isPaused && !laneComplete;
                return (
                  <div
                    key={lane.id}
                    className="relative rounded-[8px] border border-line bg-paper px-3.5 py-2.5 flex items-center gap-3"
                  >
                    {/* Right edge connector port */}
                    <span className="hidden lg:block absolute -right-[5px] top-1/2 -translate-y-1/2 w-2.5 h-2.5 rounded-[2px] border border-primary/50 bg-paper" />

                    {/* Rotating Orbital Gauge */}
                    <div className="relative w-9 h-9 shrink-0 flex items-center justify-center">
                      <svg
                        className="w-9 h-9 transition-transform duration-700"
                        style={{ transform: `rotate(${isSpinning ? spinAngle + idx * 60 : -90}deg)` }}
                        viewBox="0 0 36 36"
                      >
                        <circle
                          cx="18"
                          cy="18"
                          r="13"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="1.75"
                          className="text-surface-2"
                        />
                        <circle
                          cx="18"
                          cy="18"
                          r="13"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="2.25"
                          strokeLinecap="round"
                          strokeDasharray={81.68}
                          strokeDashoffset={81.68 - (81.68 * lane.progress) / 100}
                          className={laneComplete ? 'text-emerald transition-all duration-500' : 'text-primary transition-all duration-500'}
                        />
                        {/* Orbiting node dots */}
                        {!laneComplete && (
                          <>
                            <circle cx="18" cy="5" r="2" className="fill-primary" />
                            <circle cx="31" cy="18" r="1.5" className="fill-primary/60" />
                          </>
                        )}
                      </svg>
                      {laneComplete ? (
                        <Check size={12} className="absolute text-emerald" strokeWidth={2.5} />
                      ) : (
                        <span className="absolute w-1.5 h-1.5 rounded-full bg-primary/80" />
                      )}
                    </div>

                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-ink truncate">
                          {lane.title}
                        </span>
                        <span className="text-[10px] font-mono text-muted shrink-0">
                          {lane.sublabel}
                        </span>
                      </div>

                      <div className="flex items-center gap-3 text-[10px] font-mono mt-0.5">
                        {(['detect', 'repair', 'verify'] as const).map((st) => (
                          <span
                            key={st}
                            className={
                              lane.stage === st
                                ? 'text-primary font-semibold'
                                : 'text-muted'
                            }
                          >
                            {st}
                          </span>
                        ))}
                      </div>

                      <div className="mt-1.5 h-1 w-full rounded-full bg-surface-2 overflow-hidden">
                        <div
                          className={`h-full transition-all duration-500 ${
                            laneComplete ? 'bg-emerald' : 'bg-primary'
                          }`}
                          style={{ width: `${lane.progress}%` }}
                        />
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Connector 2 -> 3 */}
            <div className="hidden lg:flex items-center justify-center h-40">
              <svg viewBox="0 0 28 144" className="w-7 h-36 text-ink/30" fill="none">
                <path d="M0 22 C14 22, 14 72, 28 72" stroke="currentColor" strokeWidth="1.25" />
                <path d="M0 72 L28 72" stroke="currentColor" strokeWidth="1.25" />
                <path d="M0 122 C14 122, 14 72, 28 72" stroke="currentColor" strokeWidth="1.25" />
              </svg>
            </div>

            {/* Column 3: Review Gate Diamond */}
            <div className="flex lg:flex-col items-center justify-center gap-2 py-2">
              <span className="px-2 py-0.5 rounded-[4px] border border-line bg-paper text-[10px] font-mono text-muted whitespace-nowrap">
                bundle · sha
              </span>
              <div className="relative flex items-center justify-center my-0.5">
                <svg viewBox="0 0 60 60" className="w-[58px] h-[58px]">
                  <path
                    d="M30 4 A26 26 0 0 1 56 30"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.5"
                    strokeLinecap="round"
                    className={isCompleted ? 'text-emerald' : 'text-primary'}
                  />
                </svg>
                <div className="absolute w-10 h-10 rotate-45 rounded-[6px] bg-ink border border-primary/50 flex items-center justify-center">
                  <UserCheck size={15} className="-rotate-45 text-paper" />
                </div>
              </div>
              <div className="text-center leading-tight">
                <div className="text-xs font-bold text-ink whitespace-nowrap">review gate</div>
                <div className="text-[11px] text-muted whitespace-nowrap">human approves</div>
              </div>
            </div>

            {/* Connector 3 -> 4 */}
            <div className="hidden lg:flex items-center justify-center">
              <svg viewBox="0 0 26 20" className="w-[26px] h-5 text-ink/60" fill="none">
                <path d="M0 10 L22 10" stroke="currentColor" strokeWidth="1.5" />
                <path d="M17 5 L23 10 L17 15" stroke="currentColor" strokeWidth="1.5" />
              </svg>
            </div>

            {/* Column 4: Verified Output Card */}
            <div
              className={`rounded-[8px] border-2 bg-paper p-3 flex flex-col justify-between gap-2 transition-colors ${
                isCompleted ? 'border-emerald/70' : 'border-primary/70'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-xs font-bold text-ink">Verified Output</div>
                  <div className="text-[11px] font-mono text-primary font-semibold">
                    {displayShipped} verified fix{displayShipped === 1 ? '' : 'es'}
                  </div>
                </div>
                <span
                  className={`w-2 h-2 rounded-full mt-1 ${
                    isCompleted ? 'bg-emerald' : 'bg-primary animate-pulse'
                  }`}
                />
              </div>

              <div className="h-14 flex items-end gap-1 pt-1">
                {THROUGHPUT_BARS.map((height, i) => {
                  const threshold = ((i + 1) / THROUGHPUT_BARS.length) * 100;
                  const active = liveMode ? clampedProg >= threshold - 8 : true;
                  return (
                    <div
                      key={i}
                      className={`flex-1 rounded-t-[2px] transition-all duration-500 ${
                        active ? (isCompleted ? 'bg-emerald' : 'bg-primary') : 'bg-surface-2'
                      }`}
                      style={{ height: `${height}%` }}
                    />
                  );
                })}
              </div>

              <div className="text-[10px] font-mono text-muted whitespace-nowrap">
                {liveMode ? `${clampedProg}% pipeline complete` : 'effort per fix, day 1 to now'}
              </div>
            </div>
          </div>
        </div>

        {/* Software Factory Self-Healing Feedback U-Loop */}
        <div className="relative mt-0 pt-0">
          {/* Desktop dashed feedback SVG track connecting back up into Work Queue */}
          <div className="hidden lg:block relative h-[86px] w-full">
            <svg
              viewBox="0 0 920 86"
              preserveAspectRatio="none"
              className="w-full h-full text-amber-600/75"
              fill="none"
            >
              {/* Soft background loop band */}
              <path
                d="M104 0 L104 42 Q104 54 116 54 L792 54 Q804 54 804 42 L804 0"
                stroke="rgba(128, 105, 255, 0.08)"
                strokeWidth="12"
              />
              {/* Main dashed U-turn line returning up to Work Queue */}
              <path
                d="M804 0 L804 42 Q804 54 792 54 L116 54 Q104 54 104 42 L104 4"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeDasharray="4 4"
              />
              {/* Drop-down from Review Gate */}
              <path
                d="M652 0 L652 54"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeDasharray="4 4"
              />
              {/* Upward arrow tip into bottom of Work Queue */}
              <path
                d="M99 10 L104 3 L109 10"
                stroke="currentColor"
                strokeWidth="1.5"
              />
            </svg>

            {/* Left Feedback Annotation */}
            <div className="hidden lg:block absolute left-[126px] top-2 text-left leading-snug">
              <div className="text-[10px] font-mono font-semibold text-amber-700 uppercase tracking-[0.06em]">
                NEXT LOOP
              </div>
              <div className="text-[11px] italic text-muted">
                retries start grounded
              </div>
            </div>

            {/* Right Feedback Annotation */}
            <div className="hidden lg:block absolute right-[282px] top-2 text-right leading-snug">
              <div className="text-[10px] font-mono font-semibold text-amber-700 uppercase tracking-[0.06em]">
                LESSON
              </div>
              <div className="text-[11px] italic text-muted">
                every check logs evidence
              </div>
            </div>

            {/* Far Right Self-Healing Annotation */}
            <div className="hidden lg:block absolute right-[132px] top-3 text-left leading-snug">
              <div className="text-[10px] font-mono font-semibold text-amber-700 uppercase tracking-[0.06em]">
                SELF-HEALING
              </div>
              <div className="text-[11px] italic text-muted">
                failed checks re-queue
              </div>
            </div>

            {/* Center Brain Node sitting directly on the U-Loop track */}
            <div className="absolute left-1/2 -translate-x-1/2 top-3 rounded-[8px] border border-primary/50 bg-paper px-4 py-2 text-center shadow-none min-w-[168px]">
              <div className="text-xs font-semibold text-ink">CodeGuard Brain</div>
              <div className="text-[10px] font-mono text-muted">
                {displayEvents} {liveMode ? 'live events' : 'grounded rules'}
              </div>
              <div className="mt-1.5 flex flex-col items-center gap-1">
                <div className="flex items-center gap-1">
                  {Array.from({ length: 6 }).map((_, idx) => (
                    <span key={idx} className="w-3 h-1 rounded-[1px] bg-amber-600/80" />
                  ))}
                </div>
                <div className="flex items-center gap-1">
                  {Array.from({ length: 6 }).map((_, idx) => (
                    <span key={idx} className="w-3 h-1 rounded-[1px] bg-primary/70" />
                  ))}
                </div>
              </div>
              <span className="inline-block mt-1.5 px-2.5 py-0.5 rounded-full border border-primary/40 bg-paper text-[10px] font-mono text-primary font-semibold whitespace-nowrap">
                4 SELF-HEAL
              </span>
            </div>
          </div>

          {/* Compact mobile fallback for Self-Healing Feedback */}
          <div className="lg:hidden mt-4 pt-3 border-t border-dashed border-line flex items-center justify-between gap-3">
            <div>
              <div className="text-xs font-semibold text-ink">CodeGuard Brain · 4 SELF-HEAL</div>
              <div className="text-[11px] text-muted">
                {displayEvents} {liveMode ? 'live events' : 'grounded rules'} · failed checks feed back into queue
              </div>
            </div>
          </div>
        </div>

        {/* Bottom Caption + Subtle Pause Toggle */}
        <div className="mt-4 lg:mt-6 flex items-center justify-between gap-3">
          <div className="hidden sm:block w-20" />
          <div className="text-center text-[10px] font-mono uppercase tracking-[0.09em] text-muted flex-1">
            {liveMode
              ? 'LIVE SOFTWARE FACTORY · REAL-TIME SANDBOX & VERIFICATION LOOP'
              : 'ILLUSTRATIVE PIPELINE · REAL TELEMETRY STREAMS LIVE PER AUDIT'}
          </div>
          <button
            type="button"
            onClick={() => setIsPaused((p) => !p)}
            aria-pressed={isPaused}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[6px] border border-line bg-paper hover:border-primary text-[11px] font-mono text-ink whitespace-nowrap transition-colors cursor-pointer shrink-0"
          >
            {isPaused ? <Play size={12} /> : <Pause size={12} />}
            <span>{isPaused ? 'Resume' : 'Pause'}</span>
          </button>
        </div>
      </div>
    </section>
  );
};
