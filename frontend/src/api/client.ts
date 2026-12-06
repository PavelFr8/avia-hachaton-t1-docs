// Клиент API (docs/contract.md, раздел 5). В режиме моков — данные из contracts/.
import { searchTopics } from '../help/search'
import { demoDecisions, demoDocuments, demoFindingsWithDecisions, demoMetrics, demoRuns, demoText, documentsForDemoRun, mockHelpTopics, saveDemoDecision } from './mocks'
import type {
  AdminMetrics,
  AnalysisRequest,
  AnalysisRun,
  Decision,
  DecisionIn,
  Document,
  DocumentPatch,
  DocumentText,
  DraftResult,
  Finding,
  FindingFilters,
  Health,
  HelpAnswer,
  HelpQuestion,
  HelpTopic,
  RequirementGroup,
} from './types'

export const useMocks = import.meta.env.VITE_USE_MOCKS === 'true'

export type ExportFormat = 'json' | 'html' | 'docx'
/** Что ещё положить в архив рядом с отчётом (docs/contract.md, раздел 9). */
export type ArchivePart = 'drafts' | 'diffs'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, init)
  return readJson<T>(response)
}

async function readJson<T>(response: Response): Promise<T> {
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
  listHelpTopics: (): Promise<HelpTopic[]> =>
    useMocks ? Promise.resolve(mockHelpTopics) : request('/help/topics'),

  askHelp: (body: HelpQuestion): Promise<HelpAnswer> =>
    useMocks ? Promise.resolve(searchTopics(body.question, mockHelpTopics)) : request('/help/ask', jsonBody(body)),

  getHealth: (): Promise<Health> =>
    useMocks
      ? Promise.resolve({ status: 'ok', contract_version: '1.0', llm_mode: 'off' })
      : request('/health'),

  listDocuments: async (runId?: string): Promise<Document[]> => {
    if (useMocks) return runId ? documentsForDemoRun(runId) : demoDocuments
    return request(runId ? `/documents?run_id=${encodeURIComponent(runId)}` : '/documents')
  },

  getDocumentText: async (docId: string, runId?: string): Promise<DocumentText> => {
    if (useMocks) {
      if (runId && !documentsForDemoRun(runId).some(d => d.doc_id === docId)) throw new Error('Документ не найден')
      return demoText(docId)
    }
    const query = runId ? `?run_id=${encodeURIComponent(runId)}` : ''
    return request(`/documents/${encodeURIComponent(docId)}/text${query}`)
  },

  uploadDocuments: (files: File[]): Promise<Document[]> => {
    if (useMocks) return Promise.reject(new Error('Загрузка доступна при подключении к API'))
    const form = new FormData()
    files.forEach((file) => form.append('files', file))
    return request('/documents', { method: 'POST', body: form })
  },

  deleteDocument: async (docId: string): Promise<void> => {
    if (useMocks) throw new Error('Документы демонстрационного набора доступны для просмотра')
    const response = await fetch(`/api/documents/${docId}`, { method: 'DELETE' })
    if (!response.ok) throw new Error(`${response.status} ${response.statusText}`)
  },

  /** Ручная правка сведений документа, если шапку не удалось распознать. */
  updateDocument: (docId: string, patch: DocumentPatch): Promise<Document> => {
    if (useMocks) return Promise.reject(new Error('Сведения можно изменить при подключении к API'))
    return request(`/documents/${encodeURIComponent(docId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    })
  },

  startAnalysis: (body: AnalysisRequest): Promise<AnalysisRun> =>
    useMocks ? Promise.resolve(demoRuns[0]) : request('/analyses', jsonBody(body)),

  listAnalyses: (): Promise<AnalysisRun[]> =>
    useMocks ? Promise.resolve(demoRuns) : request('/analyses'),

  getAnalysis: async (runId: string): Promise<AnalysisRun> => {
    if (!useMocks) return request(`/analyses/${runId}`)
    const run = demoRuns.find((item) => item.run_id === runId)
    if (!run) throw new Error('Запуск не найден')
    return run
  },

  listFindings: (runId: string, filters: FindingFilters = {}): Promise<Finding[]> => {
    if (useMocks) return Promise.resolve(filterFindings(demoFindingsWithDecisions(runId), filters))
    const query = new URLSearchParams(
      Object.entries(filters).filter(([, value]) => Boolean(value)) as [string, string][],
    )
    return request(`/analyses/${runId}/findings?${query}`)
  },

  listRequirementGroups: async (runId: string): Promise<RequirementGroup[] | null> => {
    if (useMocks) return null
    const response = await fetch(`/api/analyses/${encodeURIComponent(runId)}/groups`)
    if ([404, 405, 501].includes(response.status) || (response.ok && response.headers.get('content-type')?.includes('text/html'))) return null
    return readJson<RequirementGroup[]>(response)
  },

  acceptRequirementGroup: (runId: string, groupId: string): Promise<RequirementGroup> =>
    request(`/analyses/${encodeURIComponent(runId)}/groups/${encodeURIComponent(groupId)}/accept`, { method: 'POST' }),

  decide: async (runId: string, findingId: string, body: DecisionIn): Promise<Decision> =>
    useMocks ? saveDemoDecision(runId, findingId, body) : request(`/analyses/${runId}/findings/${findingId}/decisions`, jsonBody(body)),

  listDecisions: (runId?: string): Promise<Decision[]> => {
    if (useMocks) return Promise.resolve(demoDecisions(runId))
    return request(runId ? `/decisions?run_id=${encodeURIComponent(runId)}` : '/decisions')
  },

  createDraft: (runId: string): Promise<DraftResult> => {
    if (useMocks) return Promise.reject(new Error('Черновик собирается при подключении к API'))
    return request(`/analyses/${runId}/draft`, { method: 'POST' })
  },

  exportUrl: (runId: string, format: ExportFormat = 'json'): string =>
    `/api/analyses/${runId}/export?format=${format}`,

  /** Архив от сервиса выгрузки: отчёт в выбранных форматах (по папке на формат) и части архива. */
  exportArchiveUrl: (runId: string, reports: ExportFormat[], include: ArchivePart[]): string =>
    `/api/exports/${runId}?` + new URLSearchParams([
      ...reports.map(report => ['report', report]),
      ...include.map(part => ['include', part]),
    ]),

  getAdminMetrics: async (runId?: string): Promise<AdminMetrics> =>
    useMocks ? demoMetrics(runId) : request(runId ? '/admin/metrics?run_id=' + encodeURIComponent(runId) : '/admin/metrics'),
}
