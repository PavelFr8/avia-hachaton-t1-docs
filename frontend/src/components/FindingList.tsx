import { SEVERITY_LABELS, TYPE_LABELS, VERDICT_LABELS } from '../api/labels'
import type { Document, Finding } from '../api/types'

type Props = {
  findings: Finding[]
  documents?: Record<string, Document>
  selectedId?: string
  onSelect?: (findingId: string) => void
}

export function FindingList({ findings, documents = {}, selectedId, onSelect }: Props) {
  if (findings.length === 0) return <p>Находок нет.</p>
  const fileName = (docId: string) => documents[docId]?.file_name ?? docId
  return (
    <ul className="finding-list">
      {findings.map((finding) => (
        <li key={finding.finding_id} data-verdict={finding.verdict}>
          <button
            type="button"
            className="finding-list__item"
            aria-current={finding.finding_id === selectedId}
            onClick={() => onSelect?.(finding.finding_id)}
          >
            <span className="finding-list__head">
              <span className="badge" data-verdict={finding.verdict}>
                {VERDICT_LABELS[finding.verdict]}
              </span>
              <span className="finding-list__type">{TYPE_LABELS[finding.type]}</span>
              {finding.severity && <span>· {SEVERITY_LABELS[finding.severity]}</span>}
              <span className="finding-list__id">{finding.finding_id}</span>
            </span>
            <strong className="finding-list__title">{finding.claim_a.attribute ?? finding.claim_a.entity ?? finding.claim_a.span.clause_label}</strong>
            <span className="finding-list__quote">
              {fileName(finding.claim_a.doc_id)}, {finding.claim_a.span.clause_label}: «
              {finding.claim_a.span.quote}»
            </span>
            <span className="finding-list__quote">
              {fileName(finding.claim_b.doc_id)}, {finding.claim_b.span.clause_label}: «
              {finding.claim_b.span.quote}»
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
}
