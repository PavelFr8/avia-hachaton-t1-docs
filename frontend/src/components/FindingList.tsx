import { Link } from 'react-router-dom'
import { VERDICT_LABELS } from '../api/labels'
import type { Document, Finding } from '../api/types'
import { chosenVariant, evidenceValue, findingSubject } from './reviewPresentation'

const VARIANT_ICONS: Record<string, string> = { 'Новый вариант': '✎', 'Отклонено': '✕' }

/** Статус находки: какой вариант выбрал эксперт, или «Требует решения». */
export function FindingStatus({ finding }: { finding: Finding }) {
  const variant = chosenVariant(finding)
  return <span className="rv-badge" data-done={Boolean(variant)} data-action={finding.decision?.action}>
    <span aria-hidden="true">{variant ? VARIANT_ICONS[variant] ?? '✓' : '⚠'}</span> <span>{variant ?? 'Требует решения'}</span>
  </span>
}

type Props = {
  findings: Finding[]
  documents: Record<string, Document>
  detailUrl: (id: string) => string
}

export function FindingList({ findings, documents, detailUrl }: Props) {
  if (!findings.length) return <p className="rv-empty">По выбранным условиям находок нет.</p>
  return <div className="rv-table-wrap"><table className="rv-table">
    <caption className="rv-sr">Результаты проверки документов</caption>
    <thead><tr><th>Находка</th><th>Первый источник</th><th>Второй источник</th><th>Решение</th><th><span className="rv-sr">Открыть</span></th></tr></thead>
    <tbody>{findings.map(finding => <tr key={finding.finding_id}>
      <td><Link className="rv-name" to={detailUrl(finding.finding_id)}>{findingSubject(finding)}</Link>
        <small>{[finding.claim_a.entity, VERDICT_LABELS[finding.verdict]].filter(Boolean).join(' · ')}</small></td>
      {[finding.claim_a, finding.claim_b].map((claim, index) => <td key={claim.claim_id} data-label={index ? 'Второй источник' : 'Первый источник'}>
        {evidenceValue(claim) && <mark>{evidenceValue(claim)}</mark>}
        <span className="rv-table-excerpt">{claim.span.quote}</span>
        <small>{documents[claim.doc_id]?.file_name ?? claim.doc_id} · {claim.span.clause_label}</small>
      </td>)}
      <td><FindingStatus finding={finding} /></td>
      <td><Link className="rv-link" to={detailUrl(finding.finding_id)}>{finding.decision ? 'Открыть' : 'Разобрать'}&nbsp; ›</Link></td>
    </tr>)}</tbody>
  </table></div>
}
