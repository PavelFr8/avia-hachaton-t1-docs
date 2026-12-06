import { TYPE_LABELS, VERDICT_LABELS } from '../api/labels'
import type { Finding } from '../api/types'
import { findingSubject } from '../components/reviewPresentation'

export type SortKey = 'number' | 'subject' | 'type' | 'severity' | 'verdict' | 'decision'
export type Sort = { key: SortKey; direction: 'ascending' | 'descending' }

const SEVERITY_RANK: Record<string, number> = { low: 1, medium: 2, high: 3 }

/** Значение для сортировки; null всегда уходит в конец списка. */
function sortValue(finding: Finding, key: SortKey, number: number): string | number | null {
  if (key === 'number') return number
  if (key === 'subject') return findingSubject(finding)
  if (key === 'type') return TYPE_LABELS[finding.type]
  if (key === 'verdict') return VERDICT_LABELS[finding.verdict]
  if (key === 'severity') return finding.severity ? SEVERITY_RANK[finding.severity] : null
  return finding.decision ? 1 : 0
}

export function sortFindings(rows: { finding: Finding; number: number }[], sort: Sort) {
  const sign = sort.direction === 'ascending' ? 1 : -1
  return [...rows].sort((left, right) => {
    const a = sortValue(left.finding, sort.key, left.number)
    const b = sortValue(right.finding, sort.key, right.number)
    if (a === b) return left.number - right.number
    if (a === null) return 1
    if (b === null) return -1
    const order = typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b), 'ru')
    return order * sign
  })
}

/** Первое нажатие на числовую колонку — по убыванию, на текстовую — по алфавиту. */
export const FIRST_DIRECTION: Record<SortKey, Sort['direction']> = {
  number: 'ascending', subject: 'ascending', type: 'ascending', verdict: 'ascending', severity: 'descending', decision: 'ascending',
}

export const DEFAULT_SORT: Sort = { key: 'number', direction: 'ascending' }

/** Строки таблицы в порядке показа: с номерами из полного списка проверки. */
export function orderFindings(findings: Finding[], numberOf: (finding: Finding) => number, sort: Sort) {
  return sortFindings(findings.map(finding => ({ finding, number: numberOf(finding) })), sort)
}
