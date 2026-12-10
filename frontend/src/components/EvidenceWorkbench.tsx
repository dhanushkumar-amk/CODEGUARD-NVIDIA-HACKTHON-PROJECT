import { useId, useMemo, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import { ArrowUpRight, ChevronDown, ChevronUp, Loader2, Minimize2, Maximize2, PanelsTopLeft, X } from 'lucide-react';
import { JSONUIProvider, Renderer } from '@json-render/react';
import type { ComponentRegistry } from '@json-render/react';
import type { Spec } from '@json-render/core';
import { createEvidenceView } from '../api/client';
import type { EvidenceView, ScanReport } from '../types';
import { FixDiffViewer } from './FixDiffViewer';
import { RepairAttempts } from './RepairAttempts';

const examples = [
  'Show keyboard accessibility findings',
  'Show verified fixes and their evidence',
  'Show failed repair attempts',
];

function EvidenceCard({
  title,
  count,
  children,
}: {
  title: string;
  count?: number;
  children: ReactNode;
}) {
  const [isOpen, setIsOpen] = useState(true);
  return (
    <section className="min-w-0 rounded-lg border border-line bg-paper overflow-hidden">
      <button
        type="button"
        onClick={() => setIsOpen((prev) => !prev)}
        aria-expanded={isOpen}
        className="w-full flex items-center justify-between gap-2 px-3.5 py-2.5 bg-surface-1/60 hover:bg-surface-1 text-left transition-colors cursor-pointer"
      >
        <div className="flex items-center gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider font-mono text-ink">{title}</h3>
          {typeof count === 'number' && (
            <span className="px-1.5 py-0.5 rounded bg-paper border border-line text-[10px] font-mono text-muted">
              {count}
            </span>
          )}
        </div>
        <span className="text-muted">
          {isOpen ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
        </span>
      </button>
      {isOpen && (
        <div className="p-3 max-h-[260px] overflow-y-auto border-t border-line">
          {children}
        </div>
      )}
    </section>
  );
}

function EvidenceCanvas({ report, view }: { report: ScanReport; view: EvidenceView }) {
  const registry = useMemo<ComponentRegistry>(() => {
    const findings = new Map((report.violations ?? []).map((finding) => [finding.id, finding]));
    const fixes = new Map((report.fixes ?? []).map((fix) => [fix.violation_id, fix]));
    const evidence = new Map((report.verification_results ?? []).map((result) => [result.fix_id, result]));
    for (const record of report.unified_records ?? []) {
      findings.set(record.violation.id, record.violation);
      if (record.fix) {
        fixes.set(record.violation.id, record.fix);
        if (record.verification) evidence.set(record.fix.fix_id, record.verification);
      }
    }
    const recordsFor = (ids: string[]) => ids.flatMap((id) => {
      const finding = findings.get(id);
      if (!finding) return [];
      const fix = fixes.get(id);
      return [{ finding, fix, result: fix ? evidence.get(fix.fix_id) : undefined }];
    });

    return {
      Canvas: ({ children }) => <div className="grid min-w-0 gap-3">{children}</div>,
      FindingList: ({ element }) => {
        const items = recordsFor(element.props.ids);
        return (
          <EvidenceCard title="Findings" count={items.length}>
            <ul className="divide-y divide-line">
              {items.map(({ finding }) => (
                <li key={finding.id} className="py-1.5 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-ink">{finding.type} · {finding.severity}</span>
                    <span className="font-mono text-[11px] text-muted">{finding.file}{finding.line ? `:${finding.line}` : ''}</span>
                  </div>
                  <p className="mt-0.5 text-muted line-clamp-2">{finding.description}</p>
                </li>
              ))}
            </ul>
          </EvidenceCard>
        );
      },
      PatchDiff: ({ element }) => {
        const items = recordsFor(element.props.ids).filter(({ fix }) => Boolean(fix?.diff));
        return (
          <EvidenceCard title="Proposed changes" count={items.length}>
            <div className="grid gap-2.5">
              {items.map(({ fix }) => fix?.diff && <FixDiffViewer key={fix.fix_id} fix={fix} />)}
            </div>
          </EvidenceCard>
        );
      },
      VerificationEvidence: ({ element }) => {
        const items = recordsFor(element.props.ids).filter(({ result }) => Boolean(result));
        return (
          <EvidenceCard title="Verification evidence" count={items.length}>
            <ul className="divide-y divide-line">
              {items.map(({ finding, result }) => result && (
                <li key={finding.id} className="grid gap-0.5 py-1.5 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-ink">{finding.file} · {finding.type}</span>
                    <span className={result.verified ? 'text-emerald font-mono text-[11px]' : 'text-amber font-mono text-[11px]'}>
                      {result.verified ? 'Verified' : 'Unverified'}
                    </span>
                  </div>
                  <p className="text-muted text-[11px]">
                    Regression tests: {(result.test_status ?? 'unavailable').replace(/_/g, ' ')}
                    {result.axe_score_before != null && result.axe_score_after != null && (
                      <> · Axe {result.axe_score_before}% → {result.axe_score_after}%</>
                    )}
                  </p>
                  {result.reason && <p className="break-words text-muted text-[11px]">{result.reason.replace(/_/g, ' ')}</p>}
                </li>
              ))}
            </ul>
          </EvidenceCard>
        );
      },
      AttemptTimeline: ({ element }) => (
        <RepairAttempts attempts={recordsFor(element.props.ids).flatMap(({ finding, result }) =>
          (result?.attempts ?? []).map((attempt) => ({ ...attempt, file: finding.file }))
        )} />
      ),
    };
  }, [report]);

  const spec: Spec = {
    root: 'canvas',
    elements: {
      canvas: { type: 'Canvas', props: {}, children: view.panels.map((_, index) => `panel-${index}`) },
      ...Object.fromEntries(view.panels.map((panel, index) => [
        `panel-${index}`, { type: panel.type, props: { ids: panel.finding_ids }, children: [] },
      ])),
    },
  };

  return <JSONUIProvider registry={registry}><Renderer spec={spec} registry={registry} /></JSONUIProvider>;
}

export function EvidenceWorkbench({ report }: { report: ScanReport }) {
  const questionId = useId();
  const [question, setQuestion] = useState('');
  const [view, setView] = useState<EvidenceView | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(false);
  const [isShrunk, setIsShrunk] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending || !question.trim()) return;
    setPending(true);
    setError(false);
    setView(null);
    setIsShrunk(false);
    try {
      setView(await createEvidenceView(report.scan_id, question.trim()));
    } catch {
      setError(true);
    } finally {
      setPending(false);
    }
  }

  return (
    <section aria-labelledby={`${questionId}-title`} className="min-w-0 rounded-xl border border-line bg-surface-1 p-4 sm:p-6">
      <div className="flex items-start gap-3">
        <PanelsTopLeft className="mt-0.5 shrink-0 text-primary" size={21} aria-hidden="true" />
        <div>
          <h2 id={`${questionId}-title`} className="text-lg font-semibold text-ink">Evidence workbench</h2>
          <p className="text-sm text-muted">Ask a question to compose a view from this audit.</p>
        </div>
      </div>
      <form onSubmit={submit} className="mt-4">
        <label htmlFor={questionId} className="mb-1 block text-sm font-medium text-ink">What would you like to review?</label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input id={questionId} value={question} onChange={(event) => setQuestion(event.target.value)}
            maxLength={500} placeholder="Show keyboard fixes and their audit results"
            className="min-w-0 flex-1 rounded-md border border-line bg-paper px-3 py-2 text-sm text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary" />
          <button disabled={pending || !question.trim()} type="submit"
            className="inline-flex items-center justify-center gap-2 rounded-md bg-ink px-4 py-2 text-sm font-semibold text-paper focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:opacity-60">
            {pending ? <Loader2 className="animate-spin" size={16} aria-hidden="true" /> : <ArrowUpRight size={16} aria-hidden="true" />}
            Build view
          </button>
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {examples.map((example) => (
            <button className="rounded-full border border-line bg-paper px-3 py-1 text-xs text-ink hover:border-primary focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary"
              key={example} type="button" onClick={() => setQuestion(example)}>{example}</button>
          ))}
        </div>
      </form>
      <div aria-busy={pending}>
        {pending && <p role="status" className="mt-4 text-sm text-muted">Selecting evidence…</p>}
        {error && <p role="alert" className="mt-4 text-sm text-coral">The view could not be generated. Try again or browse the audit report below.</p>}
        {view && (view.panels.length ? (
          <div className="mt-4">
            <div className="mb-2 flex items-center justify-between gap-2 flex-wrap">
              <p role="status" className="text-xs text-muted">
                View ready · {view.panels.length} panel{view.panels.length === 1 ? '' : 's'}
              </p>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setIsShrunk((prev) => !prev)}
                  data-testid="toggle-shrink-evidence-btn"
                  className="inline-flex items-center gap-1 rounded border border-line bg-paper px-2 py-1 text-[11px] font-mono text-ink hover:border-primary transition-colors cursor-pointer"
                >
                  {isShrunk ? <Maximize2 size={11} /> : <Minimize2 size={11} />}
                  <span>{isShrunk ? 'Expand view' : 'Shrink view'}</span>
                </button>
                <button
                  type="button"
                  onClick={() => setView(null)}
                  aria-label="Clear evidence view"
                  className="inline-flex items-center gap-1 rounded border border-line bg-paper px-2 py-1 text-[11px] font-mono text-muted hover:text-ink hover:border-ink/40 transition-colors cursor-pointer"
                >
                  <X size={11} />
                  <span>Clear</span>
                </button>
              </div>
            </div>
            {!isShrunk && <EvidenceCanvas report={report} view={view} />}
          </div>
        ) : <p role="status" className="mt-4 text-sm text-muted">No matching evidence found. Try a different question.</p>)}
      </div>
    </section>
  );
}
