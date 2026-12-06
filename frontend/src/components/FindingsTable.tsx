import type { KeyboardEvent } from 'react'
import { RULE_SHORT_LABELS, SEVERITY_LABELS, TYPE_LABELS, VERDICT_LABELS } from '../api/labels'
import type { Claim, Document, Finding } from '../api/types'
import { FIRST_DIRECTION, orderFindings, type Sort, type SortKey } from '../findings/sort'
import { FindingStatus } from './FindingList'
import { evidenceValue, findingSubject } from './reviewPresentation'

type Props = {
  findings: Finding[]
  /** Номер находки в полном списке проверки: не меняется от фильтров и сортировки. */
  numberOf: (finding: Finding) => number
  documents: Record<string, Document>
  selectedId?: string
  onSelect: (finding: Finding) => void
  sort: Sort
  onSortChange: (sort: Sort) => void
}

function Source({ claim, documents }: { claim: Claim; documents: Record<string, Document> }) {
  const value = evidenceValue(claim)
  return <>
    {value && <b className="erp-value">{value}</b>}
    <span className="erp-source">{documents[claim.doc_id]?.file_name ?? claim.doc_id}, {claim.span.clause_label}</span>
  </>
}

export function FindingsTable({ findings, numberOf, documents, selectedId, onSelect, sort, onSortChange }: Props) {
  const rows = orderFindings(findings, numberOf, sort)

  function toggleSort(key: SortKey) {
    onSortChange(sort.key === key
      ? { key, direction: sort.direction === 'ascending' ? 'descending' : 'ascending' }
      : { key, direction: FIRST_DIRECTION[key] })
  }

  function moveSelection(event: KeyboardEvent<HTMLTableRowElement>, index: number) {
    const step = event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : 0
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onSelect(rows[index].finding)
      return
    }
    const target = rows[index + step]
    if (!step || !target) return
    event.preventDefault()
    onSelect(target.finding)
    const next = event.currentTarget.parentElement?.children[index + step] as HTMLElement | undefined
    next?.focus()
  }

  const header = (key: SortKey, label: string, className?: string) =>
    <th className={className} aria-sort={sort.key === key ? sort.direction : undefined}>
      <button type="button" onClick={() => toggleSort(key)}>{label}
        <span aria-hidden="true">{sort.key === key ? (sort.direction === 'ascending' ? '▲' : '▼') : ''}</span>
      </button>
    </th>

  return <table className="erp-grid">
    <caption className="rv-sr">Результаты проверки документов</caption>
    <thead><tr>
      {header('number', '№', 'erp-col-number')}
      {header('decision', 'Решение', 'erp-col-decision')}
      {header('subject', 'Объект', 'erp-col-subject')}
      {header('type', 'Тип', 'erp-col-type')}
      {header('severity', 'Критичность', 'erp-col-severity')}
      {header('verdict', 'Вердикт', 'erp-col-verdict')}
      <th className="erp-col-source">Документ А</th>
      <th className="erp-col-source">Документ Б</th>
      <th className="erp-col-rule">Правило</th>
    </tr></thead>
    <tbody>{rows.map(({ finding, number }, index) => {
      const selected = finding.finding_id === selectedId
      const tabIndex = selected || (!selectedId && index === 0) ? 0 : -1
      return <tr key={finding.finding_id} data-finding={finding.finding_id} aria-current={selected ? 'true' : undefined}
        tabIndex={tabIndex} onClick={() => onSelect(finding)} onKeyDown={event => moveSelection(event, index)}>
        <td className="erp-col-number">{number}</td>
        <td className="erp-col-decision"><span className="erp-decision"><FindingStatus finding={finding} /></span></td>
        <td className="erp-col-subject">{findingSubject(finding)}<small>{TYPE_LABELS[finding.type]}</small></td>
        <td className="erp-col-type">{TYPE_LABELS[finding.type]}</td>
        <td className="erp-col-severity">{finding.severity
          ? <span className="erp-severity" data-severity={finding.severity}>{SEVERITY_LABELS[finding.severity]}</span>
          : <span className="erp-dash">—</span>}</td>
        <td className="erp-col-verdict" data-verdict={finding.verdict}>{VERDICT_LABELS[finding.verdict]}</td>
        <td className="erp-col-source"><Source claim={finding.claim_a} documents={documents} /></td>
        <td className="erp-col-source"><Source claim={finding.claim_b} documents={documents} /></td>
        <td className="erp-col-rule">{finding.resolution.rule ? RULE_SHORT_LABELS[finding.resolution.rule] : '—'}</td>
      </tr>
    })}</tbody>
  </table>
}
