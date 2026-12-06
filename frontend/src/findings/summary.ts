import { SEVERITY_LABELS, TYPE_LABELS, VERDICT_LABELS } from '../api/labels'
import type { Document, Finding } from '../api/types'
import { findingSubject } from '../components/reviewPresentation'

type Severity = keyof typeof SEVERITY_LABELS

// highest — высшая критичность в группе; заполняется только в byType.
export type Count = { key: string; label: string; total: number; open: number; highest?: Severity }
export type PairCount = { a: string; b: string; total: number }
export type RunSummary = {
  total: number
  open: number
  decided: number
  conflicts: number
  highConflicts: number
  compatible: number
  byType: Count[]
  byVerdict: Count[]
  bySeverity: Count[]
  pairs: PairCount[]
}

function countBy(findings: Finding[], labels: Record<string, string>, keyOf: (f: Finding) => string | null | undefined) {
  return Object.entries(labels).flatMap(([key, label]) => {
    const group = findings.filter(f => keyOf(f) === key)
    return group.length ? [{ key, label, total: group.length, open: group.filter(f => !f.decision).length }] : []
  })
}

function highestSeverity(group: Finding[]): Severity | undefined {
  const levels = Object.keys(SEVERITY_LABELS) as Severity[]
  return levels.find(level => group.some(f => f.severity === level))
}

export function summarize(findings: Finding[], documents: Record<string, Document>): RunSummary {
  const open = findings.filter(f => !f.decision).length
  const conflicts = findings.filter(f => f.verdict === 'conflict')
  const fileName = (docId: string) => documents[docId]?.file_name ?? docId
  const pairTotals = new Map<string, PairCount>()
  for (const f of findings) {
    const [a, b] = [fileName(f.claim_a.doc_id), fileName(f.claim_b.doc_id)].sort()
    const key = `${a}\n${b}`
    pairTotals.set(key, { a, b, total: (pairTotals.get(key)?.total ?? 0) + 1 })
  }
  return {
    total: findings.length,
    open,
    decided: findings.length - open,
    conflicts: conflicts.length,
    highConflicts: conflicts.filter(f => f.severity === 'high').length,
    compatible: findings.filter(f => f.verdict === 'compatible').length,
    byType: countBy(findings, TYPE_LABELS, f => f.type)
      .map(count => ({ ...count, highest: highestSeverity(findings.filter(f => f.type === count.key)) })),
    byVerdict: countBy(findings, VERDICT_LABELS, f => f.verdict),
    bySeverity: countBy(findings, SEVERITY_LABELS, f => f.severity),
    pairs: [...pairTotals.values()].sort((x, y) => y.total - x.total),
  }
}

const facets = ['verdict', 'type', 'severity'] as const

export function scopeFindings(findings: Finding[], params: URLSearchParams, documents: Record<string, Document>): Finding[] {
  const tab = params.get('status') ?? 'all'
  const search = (params.get('q') ?? '').trim().toLocaleLowerCase('ru')
  return findings.filter(f => {
    if (tab === 'open' && f.decision || tab === 'done' && !f.decision) return false
    if (facets.some(key => params.get(key) && f[key] !== params.get(key))) return false
    const doc = params.get('doc')
    if (doc && f.claim_a.doc_id !== doc && f.claim_b.doc_id !== doc) return false
    return !search || [
      findingSubject(f), f.finding_id, VERDICT_LABELS[f.verdict],
      ...[f.claim_a, f.claim_b].flatMap(c => [c.span.quote, c.span.clause_label, documents[c.doc_id]?.file_name]),
    ].join(' ').toLocaleLowerCase('ru').includes(search)
  })
}
