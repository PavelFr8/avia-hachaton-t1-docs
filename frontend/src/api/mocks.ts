// Моки из contracts/ — фронт работает без бэка (VITE_USE_MOCKS=true).
import adminMetricsSample from '@contracts/admin-metrics.sample.json'
import documentsSample from '@contracts/documents.sample.json'
import findingsSample from '@contracts/findings.sample.json'
import type { AdminMetrics, AnalysisRun, Document, Finding } from './types'

export const mockDocuments = documentsSample as unknown as Document[]
export const mockFindings = findingsSample as unknown as Finding[]
export const mockAdminMetrics = adminMetricsSample as unknown as AdminMetrics

export const mockRun: AnalysisRun = {
  run_id: 'RUN-0001',
  status: 'done',
  created_at: '2026-12-06T10:00:00+03:00',
  finished_at: '2026-12-06T10:00:04+03:00',
  analysis_date: '2026-12-06',
  llm_mode: 'online',
  doc_ids: mockDocuments.map((document) => document.doc_id),
  stage: null,
  counts: null,
  findings_by_verdict: { conflict: 8, compatible: 3, version: 2, insufficient_data: 2 },
  llm_invariance: true,
  error: null,
}
