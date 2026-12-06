// Моки из contracts/ — фронт работает без бэка (VITE_USE_MOCKS=true).
import adminMetricsSample from '@contracts/admin-metrics.sample.json'
import documentsSample from '@contracts/documents.sample.json'
import findingsSample from '@contracts/findings.sample.json'
import helpTopicsSample from '@contracts/help_topics.sample.json'
import { reviewPair } from './reviewPair'
import { reviewFinding, reviewRun } from './reviewDemo'
import type { AdminMetrics, AnalysisRun, Decision, DecisionIn, Document, DocumentText, Finding, HelpTopic } from './types'

export const mockDocuments = documentsSample as unknown as Document[]
export const mockFindings = findingsSample as unknown as Finding[]
export const mockHelpTopics = helpTopicsSample as HelpTopic[]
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

export const demoRuns = [reviewRun, mockRun]
export const demoDocuments = [...reviewPair.map(({ document }) => document), ...mockDocuments]

export function documentsForDemoRun(runId: string): Document[] {
  const run = demoRuns.find(r => r.run_id === runId)
  if (!run) throw new Error('Запуск не найден')
  return demoDocuments.filter(d => run.doc_ids.includes(d.doc_id))
}

const setATexts = import.meta.glob<string>('../../../corpus/synthetic/set_A/*.txt', {
  import: 'default', query: '?raw',
})

export async function demoText(docId: string): Promise<DocumentText> {
  const local = reviewPair.find(({ document }) => document.doc_id === docId)
  if (local) return local.text
  const document = mockDocuments.find((item) => item.doc_id === docId)
  const read = document && setATexts[`../../../corpus/synthetic/set_A/${document.file_name}`]
  if (!read) throw new Error('В примере отсутствует текст документа')
  return { doc_id: docId, source_text: await read(), clauses: [] }
}

function demoFindings(runId: string) {
  if (runId === reviewRun.run_id) return [reviewFinding]
  if (runId === mockRun.run_id) return mockFindings
  throw new Error('Запуск не найден')
}

function decisionKey(runId: string, findingId: string) {
  return `sbornik.mock.decision.v1.${runId}.${findingId}`
}

export function demoFindingsWithDecisions(runId: string): Finding[] {
  return demoFindings(runId).map((finding) => {
    const saved = localStorage.getItem(decisionKey(runId, finding.finding_id))
    return saved ? { ...finding, decision: JSON.parse(saved) as Decision } : finding
  })
}

export function saveDemoDecision(runId: string, findingId: string, body: DecisionIn): Decision {
  const finding = demoFindings(runId).find((item) => item.finding_id === findingId)
  if (!finding) throw new Error('Расхождение не найдено')
  const decision: Decision = {
    ...body,
    decision_id: findingId.replace('FND-', 'DEC-'),
    run_id: runId,
    finding_id: findingId,
    original_text: finding.proposal?.text ?? null,
    at: new Date().toISOString(),
  }
  localStorage.setItem(decisionKey(runId, findingId), JSON.stringify(decision))
  return decision
}

export function demoDecisions(runId?: string): Decision[] {
  return demoRuns
    .filter((run) => !runId || run.run_id === runId)
    .flatMap((run) => demoFindingsWithDecisions(run.run_id))
    .flatMap((finding) => (finding.decision ? [finding.decision] : []))
    .sort((a, b) => a.at.localeCompare(b.at))
}

export function demoMetrics(runId = demoRuns[0].run_id): AdminMetrics {
  const run = demoRuns.find(item => item.run_id === runId)
  if (!run) throw new Error('Проверка не найдена')
  const findings = demoFindingsWithDecisions(runId)
  const counts = (field: 'verdict' | 'type' | 'severity') => {
    const groups: Record<string, number> = {}
    for (const finding of findings) {
      const value = finding[field]
      if (value) groups[value] = (groups[value] ?? 0) + 1
    }
    return groups
  }
  const decisions = findings.flatMap(finding => finding.decision ? [finding.decision.action] : [])
  return {
    generated_at: new Date().toISOString(), run_id: runId, quality: [],
    pipeline: {
      runs_total: demoRuns.length, last_run: run.counts ?? null,
      findings_by_verdict: counts('verdict'), findings_by_type: counts('type'),
      findings_by_severity: counts('severity'), stage_timings: [],
      extraction_coverage: null, rule_share: null, llm_assist_share: null,
    },
    decisions: {
      accepted: decisions.filter(action => action === 'accept').length,
      rejected: decisions.filter(action => action === 'reject').length,
      edited: decisions.filter(action => action === 'edit').length, by_rule: [],
    },
    llm: {
      calls: 0, failures: 0, retries: 0, cache_hits: 0, rejected_by_verifier: 0,
      tokens_in: null, tokens_out: null, cost_rub: null, schema_valid_rate: null,
      latency_ms_p50: null, latency_ms_p95: null, models: [], by_task: [],
    },
  }
}
