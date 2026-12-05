import { reviewPair } from './reviewPair'
import type { AnalysisRun, Finding } from './types'

const [september, october] = reviewPair

export const reviewRun: AnalysisRun = {
  run_id: 'RUN-0002',
  status: 'done',
  created_at: '2026-12-06T10:20:00+03:00',
  finished_at: '2026-12-06T10:20:01+03:00',
  analysis_date: '2026-12-06',
  llm_mode: 'off',
  doc_ids: reviewPair.map(({ document }) => document.doc_id),
  findings_by_verdict: { conflict: 1 },
}

export const reviewFinding: Finding = {
  finding_id: 'FND-0016',
  run_id: reviewRun.run_id,
  verdict: 'conflict',
  subtype: 'limits_differ',
  type: 'dates',
  severity: 'high',
  claim_a: september.claim,
  claim_b: october.claim,
  supporting_spans: [],
  decisive_condition: 'Оба пункта задают максимальный интервал осмотра ГА-12 для самолётов RRJ-95B.',
  rule_trace: [
    { code: 'same_subject', title: 'Объект и параметр', detail: 'Периодичность осмотра гидроаккумулятора ГА-12.', outcome: 'pass' },
    { code: 'compare', title: 'Срок осмотра', detail: 'Сентябрьский регламент допускает до 12 месяцев, октябрьский — до 24.', outcome: 'fail' },
    { code: 'resolve', title: 'Дата редакции', detail: 'При равном уровне приоритета в этом примере выбрана более поздняя редакция.', outcome: 'pass' },
  ],
  resolution: {
    rule: 'newer_version',
    winner_doc_id: october.document.doc_id,
    winner_claim_id: october.claim.claim_id,
    requires_expert: false,
    reason: 'Оба регламента одного уровня. РТО-02 датирован 12 октября, РТО-01 — 15 сентября.',
    hints: [],
    missing_data: [],
  },
  confidence: 0.9,
  confidence_parts: { extraction: 0.85, scope: 1, check: 1 },
  proposal: {
    text: 'В пункте 4.2.1 РТО-01 изменить максимальный интервал осмотра с 12 до 24 месяцев по пункту 7.1.1 РТО-02.',
    target_doc_id: september.document.doc_id,
    target_clause: '4.2.1',
    replace_from: 'не реже одного раза в 12 месяцев',
    replace_to: 'не реже одного раза в 24 месяца',
    source: 'template',
  },
  explanation: 'По РТО-01 осмотр нужен в течение 12 месяцев. РТО-02 разрешает увеличить интервал до 24 месяцев.',
  explanation_source: 'template',
  llm_used: false,
  decision: null,
}
