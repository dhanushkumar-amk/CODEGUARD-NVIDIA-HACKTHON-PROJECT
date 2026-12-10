import React from 'react';
import { Check, Loader2, Circle } from 'lucide-react';
import { PIPELINE_STEPS, getStepIndexForStage, PipelineStep } from '../constants/stageLabels';

export interface StageTimelineProps {
  currentStage: string;
  isCompleted?: boolean;
  stageTitle?: string;
  stageMessage?: string;
  progress?: number;
  isLlmActive?: boolean;
  actionSlot?: React.ReactNode;
}

export const StageTimeline: React.FC<StageTimelineProps> = ({
  currentStage,
  isCompleted = false,
  stageTitle,
  stageMessage,
  progress,
  isLlmActive = false,
  actionSlot,
}) => {
  const activeIndex = isCompleted ? PIPELINE_STEPS.length : getStepIndexForStage(currentStage);
  const clampedProgress = progress != null ? Math.min(100, Math.max(0, progress)) : null;

  return (
    <div className="w-full rounded-[10px] border border-line bg-paper px-5 py-4 text-left">
      <div className="text-[11px] font-mono uppercase tracking-[0.08em] text-muted mb-3 flex items-center justify-between gap-2">
        <span>Pipeline stages</span>
        <div className="flex items-center gap-2.5">
          <span className="font-mono text-primary font-semibold">
            {Math.min(activeIndex + 1, PIPELINE_STEPS.length)} of {PIPELINE_STEPS.length}
          </span>
          {clampedProgress !== null && (
            <span
              data-testid="progress-percentage"
              className="px-2 py-0.5 rounded-full border border-primary/25 bg-primary/10 text-primary font-mono text-[10px] font-semibold"
            >
              {clampedProgress}%
            </span>
          )}
        </div>
      </div>

      <div className="grid grid-cols-3 gap-x-2 gap-y-4 sm:flex sm:items-start sm:gap-0">
        {PIPELINE_STEPS.map((step: PipelineStep, index: number) => {
          const isDone = index < activeIndex || isCompleted;
          const isActive = index === activeIndex && !isCompleted;
          const isUpcoming = index > activeIndex && !isCompleted;
          const isLlmStep = step.id === 'diagnose' || step.id === 'fix';
          const isTavilyStep = step.id === 'grounding';

          return (
            <React.Fragment key={step.id}>
              <div
                data-testid={`timeline-step-${step.id}`}
                aria-current={isActive ? "step" : undefined}
                className={`flex flex-col items-center flex-1 min-w-0 ${isUpcoming ? 'opacity-40' : ''}`}
              >
                {/* Step indicator */}
                <div
                  className={`w-7 h-7 rounded-full flex items-center justify-center text-xs font-mono mb-1.5 ${
                    isDone
                      ? 'border border-ink/20 bg-surface-1 text-ink'
                      : isActive
                      ? 'border-2 border-primary bg-primary/10 text-primary ring-2 ring-primary/20 ring-offset-1 animate-pulse'
                      : 'border border-line bg-transparent text-muted/30'
                  }`}
                >
                  {isDone ? (
                    <Check size={13} strokeWidth={2.5} />
                  ) : isActive ? (
                    <Loader2 size={13} className="animate-spin" />
                  ) : (
                    <Circle size={8} />
                  )}
                </div>

                {/* Step label */}
                <div className="text-center min-w-0 px-1 flex flex-col items-center">
                  <div
                    className={`text-[11px] font-mono uppercase tracking-[0.08em] truncate ${
                      isActive ? 'text-primary font-semibold' : isDone ? 'text-ink font-medium' : 'text-muted'
                    }`}
                  >
                    {step.shortLabel}
                  </div>

                  {/* AI LLM / Tavily call indicator tag */}
                  {isActive && isLlmStep && (
                    <span className="inline-block mt-0.5 px-1 py-0.2 text-[9px] font-mono uppercase tracking-[0.08em] rounded-[3px] bg-primary/10 text-primary border border-primary/20">
                      Nemotron
                    </span>
                  )}
                  {isActive && isTavilyStep && (
                    <span className="inline-block mt-0.5 px-1 py-0.2 text-[9px] font-mono uppercase tracking-[0.08em] rounded-[3px] bg-emerald/10 text-emerald border border-emerald/20">
                      Tavily
                    </span>
                  )}
                </div>
              </div>

              {/* Connector line between steps */}
              {index < PIPELINE_STEPS.length - 1 && (
                <div className="hidden items-center pt-3.5 -mx-1 sm:flex">
                  <div
                    className={`h-px w-4 sm:w-6 ${
                      index < activeIndex || isCompleted ? 'bg-ink/30' : 'bg-line'
                    }`}
                  />
                </div>
              )}
            </React.Fragment>
          );
        })}
      </div>

      {(stageTitle || stageMessage || actionSlot) && (
        <div className="mt-4 pt-3 border-t border-line flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start sm:items-center gap-2.5 min-w-0">
            <div className="w-6 h-6 rounded-[6px] bg-surface-1 border border-line flex items-center justify-center shrink-0">
              {isCompleted ? (
                <Check size={13} className="text-emerald" strokeWidth={2.5} />
              ) : (
                <Loader2 size={13} className="animate-spin text-primary" />
              )}
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                {stageTitle && (
                  <span
                    data-testid="active-stage-label"
                    className="text-xs font-semibold text-ink"
                  >
                    {stageTitle}
                  </span>
                )}
                {isLlmActive && (
                  <span className="inline-flex items-center px-1.5 py-0.5 rounded-[4px] text-[10px] font-mono uppercase tracking-[0.08em] font-medium bg-primary/10 text-primary border border-primary/20">
                    Nemotron
                  </span>
                )}
              </div>
              {stageMessage && (
                <p
                  data-testid="live-stage-message"
                  className="text-xs text-muted font-mono truncate mt-0.5"
                >
                  {stageMessage}
                </p>
              )}
            </div>
          </div>

          {actionSlot && <div className="shrink-0">{actionSlot}</div>}
        </div>
      )}
    </div>
  );
};
