import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { createEvidenceView } from '../api/client';
import type { ScanReport } from '../types';
import { EvidenceWorkbench } from './EvidenceWorkbench';

vi.mock('../api/client', () => ({ createEvidenceView: vi.fn() }));

const report: ScanReport = {
  scan_id: 'scan-1',
  repo_url: 'https://github.com/example/app',
  branch: 'main',
  timestamp: '',
  status: 'completed',
  violations: [{ id: 'keyboard', type: 'keyboard', file: 'App.tsx', severity: 'high', description: 'Missing keyboard handling' }],
  fixes: [],
  verification_results: [],
};

describe('EvidenceWorkbench', () => {
  it('renders the generated panel from the current report evidence', async () => {
    vi.mocked(createEvidenceView).mockResolvedValueOnce({
      panels: [{ type: 'FindingList', finding_ids: ['keyboard'] }],
    });
    render(<EvidenceWorkbench report={report} />);
    fireEvent.click(screen.getByRole('button', { name: 'Show keyboard accessibility findings' }));
    fireEvent.click(screen.getByRole('button', { name: 'Build view' }));

    expect(await screen.findByText('Missing keyboard handling')).toBeVisible();
    expect(createEvidenceView).toHaveBeenCalledWith('scan-1', 'Show keyboard accessibility findings');
  });

  it('keeps the report available when planning fails', async () => {
    vi.mocked(createEvidenceView).mockRejectedValueOnce(new Error('Unavailable'));
    render(<EvidenceWorkbench report={report} />);
    fireEvent.click(screen.getByRole('button', { name: 'Show failed repair attempts' }));
    fireEvent.click(screen.getByRole('button', { name: 'Build view' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('browse the audit report');
  });
});
