// Клиент API (docs/contract.md, раздел 5). В режиме моков — данные из contracts/.
import { mockAdminMetrics, mockDocuments, mockFindings, mockRun } from './mocks'
import type {
  AdminMetrics,
  AnalysisRequest,
  AnalysisRun,
  Decision,
  DecisionIn,
  Document,
  Finding,
  FindingFilters,
  Health,
} from './types'

export const useMocks = import.meta.env.VITE_USE_MOCKS === 'true'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, init)
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(body.detail ?? `${response.status} ${response.statusText}`)
  }
  return response.json() as Promise<T>
}

function jsonBody(body: unknown): RequestInit {
  return {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }
}

export function filterFindings(findings: Finding[], filters: FindingFilters): Finding[] {
  return findings.filter(
    (finding) =>
      (!filters.verdict || finding.verdict === filters.verdict) &&
      (!filters.type || finding.type === filters.type) &&
      (!filters.severity || finding.severity === filters.severity) &&
      (!filters.doc_id ||
        [finding.claim_a.doc_id, finding.claim_b.doc_id].includes(filters.doc_id)),
  )
}

export const api = {
  getHealth: (): Promise<Health> =>
    useMocks
      ? Promise.resolve({ status: 'ok', contract_version: '1.0', llm_mode: 'off' })
      : request('/health'),

  listDocuments: (): Promise<Document[]> =>
    useMocks ? Promise.resolve(mockDocuments) : request('/documents'),

  uploadDocuments: (files: File[]): Promise<Document[]> => {
    const form = new FormData()
    files.forEach((file) => form.append('files', file))
    return request('/documents', { method: 'POST', body: form })
  },

  deleteDocument: async (docId: string): Promise<void> => {
    const response = await fetch(`/api/documents/${docId}`, { method: 'DELETE' })
    if (!response.ok) throw new Error(`${response.status} ${response.statusText}`)
  },

  startAnalysis: (body: AnalysisRequest): Promise<AnalysisRun> =>
    useMocks ? Promise.resolve(mockRun) : request('/analyses', jsonBody(body)),

  listAnalyses: (): Promise<AnalysisRun[]> =>
    useMocks ? Promise.resolve([mockRun]) : request('/analyses'),

  getAnalysis: (runId: string): Promise<AnalysisRun> =>
    useMocks ? Promise.resolve(mockRun) : request(`/analyses/${runId}`),

  listFindings: (runId: string, filters: FindingFilters = {}): Promise<Finding[]> => {
    if (useMocks) return Promise.resolve(filterFindings(mockFindings, filters))
    const query = new URLSearchParams(
      Object.entries(filters).filter(([, value]) => Boolean(value)) as [string, string][],
    )
    return request(`/analyses/${runId}/findings?${query}`)
  },

  decide: (runId: string, findingId: string, body: DecisionIn): Promise<Decision> =>
    request(`/analyses/${runId}/findings/${findingId}/decisions`, jsonBody(body)),

  exportUrl: (runId: string): string => `/api/analyses/${runId}/export?format=json`,

  getAdminMetrics: (): Promise<AdminMetrics> =>
    useMocks ? Promise.resolve(mockAdminMetrics) : request('/admin/metrics'),
}
