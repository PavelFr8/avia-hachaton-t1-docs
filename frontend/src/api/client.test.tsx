import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { FindingsTable } from '../components/FindingsTable'
import { evidenceValue } from '../components/reviewPresentation'
import { filterFindings } from './client'
import { mockFindings } from './mocks'

describe('моки из contracts/', () => {
  it('содержат все вердикты комплекта set_A', () => {
    const verdicts = new Set(mockFindings.map((finding) => finding.verdict))
    expect(mockFindings).toHaveLength(15)
    expect(verdicts).toEqual(new Set(['conflict', 'compatible', 'version', 'insufficient_data']))
  })

  it('фильтруются по вердикту и документу', () => {
    expect(filterFindings(mockFindings, { verdict: 'compatible' })).toHaveLength(3)
    const byDoc = filterFindings(mockFindings, { doc_id: 'DOC-005' })
    expect(byDoc.every((f) => [f.claim_a.doc_id, f.claim_b.doc_id].includes('DOC-005'))).toBe(true)
  })

  it('таблица показывает значения и места обеих сторон находки', () => {
    const finding = mockFindings[0]
    render(<MemoryRouter><FindingsTable findings={[finding]} numberOf={() => 1} documents={{}} onSelect={() => {}}
      sort={{ key: 'number', direction: 'ascending' }} onSortChange={() => {}} /></MemoryRouter>)
    for (const claim of [finding.claim_a, finding.claim_b]) {
      expect(screen.getByText(evidenceValue(claim)!)).toBeTruthy()
      expect(screen.getByText(`${claim.doc_id}, ${claim.span.clause_label}`)).toBeTruthy()
    }
  })
})
