import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { FindingList } from '../components/FindingList'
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

  it('список показывает обе цитаты находки', () => {
    const finding = mockFindings[0]
    render(<MemoryRouter><FindingList findings={[finding]} documents={{}} detailUrl={id => '/findings?finding=' + id}/></MemoryRouter>)
    expect(screen.getByText(finding.claim_a.span.quote)).toBeTruthy()
    expect(screen.getByText(finding.claim_b.span.quote)).toBeTruthy()
  })
})
