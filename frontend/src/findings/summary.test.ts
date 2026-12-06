import { expect, it } from 'vitest'
import { mockDocuments, mockFindings } from '../api/mocks'
import type { Document } from '../api/types'
import { scopeFindings, summarize } from './summary'

const documents: Record<string, Document> = Object.fromEntries(mockDocuments.map(d => [d.doc_id, d]))
const scope = (query: string) => scopeFindings(mockFindings, new URLSearchParams(query), documents)

it('считает общие числа по находкам', () => {
  const s = summarize(mockFindings, documents)
  expect(s).toMatchObject({ total: 15, open: 14, decided: 1, conflicts: 8, highConflicts: 6, compatible: 3 })
})

it('даёт типы без пустых в порядке TYPE_LABELS', () => {
  const s = summarize(mockFindings, documents)
  expect(s.byType.map(c => [c.key, c.total])).toEqual([
    ['numeric', 5], ['units', 2], ['dates', 4], ['terminology', 1], ['reference', 2], ['modality', 1],
  ])
  expect(s.byType[0]).toMatchObject({ label: 'Числовое значение', open: 4 })
})

it('даёт высшую критичность каждого типа, если она есть', () => {
  const s = summarize(mockFindings, documents)
  expect(s.byType.map(c => [c.key, c.highest])).toEqual([
    ['numeric', 'high'], ['units', 'medium'], ['dates', 'high'], ['terminology', 'medium'], ['reference', 'medium'], ['modality', 'high'],
  ])
  const compatibleOnly = summarize(mockFindings.filter(f => f.finding_id === 'FND-0003'), documents)
  expect(compatibleOnly.byType[0].highest).toBeUndefined()
})

it('с одним типом даёт один элемент byType', () => {
  const s = summarize(mockFindings.filter(f => f.type === 'units'), documents)
  expect(s.byType).toHaveLength(1)
  expect(s.byType[0]).toMatchObject({ key: 'units', total: 2, open: 2 })
})

it('считает вердикты и серьёзность без пустых', () => {
  const s = summarize(mockFindings, documents)
  expect(s.byVerdict.map(c => [c.key, c.total])).toEqual([
    ['conflict', 8], ['compatible', 3], ['version', 2], ['insufficient_data', 2],
  ])
  expect(s.bySeverity.map(c => [c.key, c.total])).toEqual([['high', 6], ['medium', 3]])
})

it('считает пару документов независимо от порядка claim_a и claim_b', () => {
  const pairs = summarize(mockFindings, documents).pairs
  expect(pairs[0]).toEqual({ a: 'doc1_normy_to.txt', b: 'doc4_reglament_rrj95.txt', total: 5 })
  expect(pairs.find(p => p.b === 'doc4_reglament_rrj95.txt' && p.a === 'doc2_sto_red2.txt')?.total).toBe(4)
  expect(pairs.map(p => p.total)).toEqual([...pairs.map(p => p.total)].sort((x, y) => y - x))
})

it('подставляет doc_id, если документа нет', () => {
  const pairs = summarize(mockFindings.slice(0, 1), {}).pairs
  expect(pairs).toEqual([{ a: 'DOC-001', b: 'DOC-004', total: 1 }])
})

it('scopeFindings без параметров возвращает всё', () => {
  expect(scope('')).toHaveLength(15)
})

it('scopeFindings фильтрует по типу, статусу и вердикту', () => {
  expect(scope('type=units').map(f => f.finding_id)).toEqual(['FND-0002', 'FND-0003'])
  expect(scope('status=open')).toHaveLength(14)
  expect(scope('status=done').map(f => f.finding_id)).toEqual(['FND-0001'])
  expect(scope('verdict=compatible&severity=high')).toHaveLength(0)
})

it('scopeFindings ищет по объекту, цитате и имени файла', () => {
  expect(scope('q=ДОКУМЕНТ-НЕТ')).toHaveLength(0)
  expect(scope('q=doc5_reglament').length).toBe(5)
  const subject = scope('q=' + encodeURIComponent('  масса блока клапанов  '))
  expect(subject.map(f => f.finding_id)).toContain('FND-0002')
  const quote = mockFindings[3].claim_a.span.quote.slice(0, 20)
  expect(scope('q=' + encodeURIComponent(quote)).map(f => f.finding_id)).toContain('FND-0004')
})

it('scopeFindings фильтрует по документу с любой стороны пары', () => {
  expect(scope('doc=DOC-005').map(f => f.finding_id)).toEqual(['FND-0004', 'FND-0005', 'FND-0012', 'FND-0013', 'FND-0014'])
  expect(scope('doc=DOC-003&type=reference').map(f => f.finding_id)).toEqual(['FND-0008'])
})
