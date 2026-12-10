import axios from 'axios';
import {
  BundleApproveResponse,
  BundleVerifyResponse,
  CreatePRResponse,
  EvidenceView,
  ProposedFix,
  ScanReport,
  ScanStartResponse,
  VerificationResult,
} from '../types';

export interface HealthResponse {
  status: string;
}

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
    Accept: 'application/json',
  },
});

/** Check backend health status */
export async function checkBackendHealth(): Promise<HealthResponse> {
  const response = await apiClient.get<HealthResponse>('/health');
  return response.data;
}

/** Initiate a new repository scan */
export async function startScan(
  repoUrl: string,
  branch: string = 'main'
): Promise<{ scan_id: string }> {
  const response = await apiClient.post<ScanStartResponse>('/api/scan/start', {
    repo_url: repoUrl,
    branch,
  });
  return { scan_id: response.data.scan_id };
}

/** Fetch synthesized fixes for a scan */
export async function getFixes(scanId: string): Promise<ProposedFix[]> {
  const response = await apiClient.get<ProposedFix[]>(`/api/fix/${scanId}`);
  return response.data;
}

/** Fetch sandbox verification results for a scan */
export async function getVerification(scanId: string): Promise<VerificationResult[]> {
  const response = await apiClient.get<VerificationResult[]>(`/api/verify/${scanId}`);
  return response.data;
}

/** Fetch the full consolidated audit report */
export async function getReport(scanId: string): Promise<ScanReport> {
  const response = await apiClient.get<ScanReport>(`/api/report/${scanId}`);
  return response.data;
}

/** Verify a selected bundle of patches together in a fresh sandbox */
export async function verifyBundle(
  scanId: string,
  attemptIds: string[]
): Promise<BundleVerifyResponse> {
  const response = await apiClient.post<BundleVerifyResponse>(
    `/api/report/${scanId}/verify-bundle`,
    { attempt_ids: attemptIds }
  );
  return response.data;
}

/** Explicitly approve a verified patch bundle for a pinned commit SHA */
export async function approveBundle(
  scanId: string,
  bundleHash: string,
  sourceCommitSha?: string | null
): Promise<BundleApproveResponse> {
  const response = await apiClient.post<BundleApproveResponse>(
    `/api/report/${scanId}/approve-bundle`,
    {
      bundle_hash: bundleHash,
      source_commit_sha: sourceCommitSha ?? null,
      confirmed: true,
    }
  );
  return response.data;
}

/** Create a GitHub remediation branch and open a draft pull request */
export async function createRemediationPR(
  scanId: string,
  repoUrl?: string,
  bundleHash?: string,
  sourceCommitSha?: string | null
): Promise<CreatePRResponse> {
  const body: Record<string, unknown> = {};
  if (repoUrl) body.repo_url = repoUrl;
  if (bundleHash) body.bundle_hash = bundleHash;
  if (sourceCommitSha) body.source_commit_sha = sourceCommitSha;

  const response = await apiClient.post<CreatePRResponse>(
    `/api/report/${scanId}/create-pr`,
    body
  );
  return response.data;
}

export async function createEvidenceView(scanId: string, question: string): Promise<EvidenceView> {
  const response = await apiClient.post<EvidenceView>(
    `/api/report/${encodeURIComponent(scanId)}/evidence-view`, { question }, { timeout: 20000 }
  );
  return response.data;
}
