import { VERDICT_LABELS } from '../api/labels'
import type { Finding } from '../api/types'

export function FindingList({ findings }: { findings: Finding[] }) {
  if (findings.length === 0) return <p>Находок нет.</p>
  return (
    <ul className="finding-list">
      {findings.map((finding) => (
        <li key={finding.finding_id} data-verdict={finding.verdict}>
          <strong>{VERDICT_LABELS[finding.verdict]}</strong> · {finding.type}
          {finding.severity ? ` · ${finding.severity}` : ''} · {finding.finding_id}
          <blockquote>
            {finding.claim_a.doc_id}, {finding.claim_a.span.clause_label}: «
            {finding.claim_a.span.quote}»
          </blockquote>
          <blockquote>
            {finding.claim_b.doc_id}, {finding.claim_b.span.clause_label}: «
            {finding.claim_b.span.quote}»
          </blockquote>
          <p>{finding.explanation}</p>
        </li>
      ))}
    </ul>
  )
}
