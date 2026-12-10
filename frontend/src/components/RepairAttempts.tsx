import { CheckCircle2, CircleMinus, ShieldCheck } from 'lucide-react';
import type { RepairAttempt } from '../types';

const reasons: Record<string, string> = {
  regression_tests_failed: 'Regression tests failed',
  regression_tests_inconclusive: 'Regression tests could not complete',
  violation_still_present_in_audit: 'Target accessibility violation still present',
  accessibility_score_regressed: 'Accessibility score declined',
  no_measurable_improvement: 'No measurable improvement',
  'sandbox unavailable': 'Sandbox unavailable',
};

export function RepairAttempts({ attempts }: { attempts: Array<RepairAttempt & { file: string }> }) {
  return (
    <section aria-label="Sandbox verification attempts" className="overflow-hidden rounded-xl border border-line bg-paper">
      <div className="flex items-center gap-3 border-b border-line bg-surface-1 px-4 py-4 sm:px-5">
        <ShieldCheck size={20} className="shrink-0 text-primary" aria-hidden="true" />
        <div>
          <h2 className="text-sm font-bold text-ink">Sandbox verification</h2>
          <p className="text-xs text-muted">Patch attempts and their verification results</p>
        </div>
      </div>
      {attempts.length === 0 ? (
        <p className="px-4 py-5 text-sm text-muted sm:px-5">Results will appear after a patch is checked.</p>
      ) : (
        <ol className="max-h-72 divide-y divide-line overflow-y-auto">
          {attempts.map(({ file, number, outcome, reason }, index) => (
            <li key={index} className="flex flex-wrap items-start justify-between gap-3 px-4 py-3 sm:px-5">
              <div className="min-w-0 flex-1">
                <p className="break-all font-mono text-xs font-semibold text-ink">{file}</p>
                <p className="mt-1 text-xs text-muted">
                  Attempt {number}{reason ? ` · ${reasons[reason] ?? reason}` : ''}
                </p>
              </div>
              <span className={`flex shrink-0 items-center gap-1.5 rounded-full border border-line px-2 py-1 text-xs capitalize ${outcome === 'verified' ? 'text-emerald' : 'text-muted'}`}>
                {outcome === 'verified' ? <CheckCircle2 size={13} aria-hidden="true" /> : <CircleMinus size={13} aria-hidden="true" />}
                {outcome}
              </span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
