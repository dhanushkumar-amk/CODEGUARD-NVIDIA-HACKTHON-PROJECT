import { useId, useMemo, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import { ArrowUpRight, Loader2, PanelsTopLeft } from 'lucide-react';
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

function EvidenceCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="min-w-0 rounded-lg border border-line bg-paper p-4">
      <h3 className="mb-3 text-sm font-semibold text-ink">{title}</h3>
      {children}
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
      FindingList: ({ element }) => (
        <EvidenceCard title="Findings">
          <ul className="divide-y divide-line">
            {recordsFor(element.props.ids).map(({ finding }) => (
              <li key={finding.id} className="py-2 text-sm">
                <p className="font-medium text-ink">{finding.type} · {finding.severity}</p>
                <p className="break-all font-mono text-xs text-muted">{finding.file}{finding.line ? `:${finding.line}` : ''}</p>
                <p className="mt-1 text-muted">{finding.description}</p>
              </li>
            ))}
          </ul>
        </EvidenceCard>
      ),
      PatchDiff: ({ element }) => (
        <EvidenceCard title="Proposed changes">
          <div className="grid gap-3">
            {recordsFor(element.props.ids).map(({ fix }) => fix?.diff && <FixDiffViewer key={fix.fix_id} fix={fix} />)}
          </div>
        </EvidenceCard>
      ),
      VerificationEvidence: ({ element }) => (
        <EvidenceCard title="Verification evidence">
          <ul className="divide-y divide-line">
            {recordsFor(element.props.ids).map(({ finding, result }) => result && (
              <li key={finding.id} className="grid gap-1 py-2 text-sm">
                <p className="break-all font-medium text-ink">{finding.file} · {finding.type}</p>
                <p className="text-muted">{result.verified ? 'Verified' : 'Unverified'} · Regression tests: {(result.test_status ?? 'unavailable').replace(/_/g, ' ')}</p>
                {result.axe_score_before != null && result.axe_score_after != null && (
                  <p className="text-muted">Axe score {result.axe_score_before}% → {result.axe_score_after}%</p>
                )}
                {result.reason && <p className="break-words text-muted">{result.reason.replace(/_/g, ' ')}</p>}
              </li>
            ))}
          </ul>
        </EvidenceCard>
      ),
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

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending || !question.trim()) return;
    setPending(true);
    setError(false);
    setView(null);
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
            <p role="status" className="mb-2 text-xs text-muted">View ready · {view.panels.length} panels</p>
            <EvidenceCanvas report={report} view={view} />
          </div>
        ) : <p role="status" className="mt-4 text-sm text-muted">No matching evidence found. Try a different question.</p>)}
      </div>
    </section>
  );
}
