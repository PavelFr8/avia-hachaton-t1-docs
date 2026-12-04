import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { mockDocuments, mockFindings } from '../api/mocks'
import type { Finding } from '../api/types'
import { FindingCard } from './FindingCard'

const documents = Object.fromEntries(mockDocuments.map((d) => [d.doc_id, d]))

function renderCard(finding: Finding) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <FindingCard finding={finding} documents={documents} />
    </QueryClientProvider>,
  )
}

afterEach(cleanup)

describe('карточка находки', () => {
  it('показывает файлы, пункты, обе цитаты, правило и правку', () => {
    const finding = mockFindings.find((f) => f.proposal && !f.resolution.requires_expert)!
    renderCard(finding)
    for (const claim of [finding.claim_a, finding.claim_b]) {
      expect(screen.getAllByText(documents[claim.doc_id].file_name).length).toBeGreaterThan(0)
      expect(screen.getByText(claim.span.quote)).toBeTruthy()
    }
    expect(screen.getByText(finding.decisive_condition)).toBeTruthy()
    expect(screen.getByText('Предложенная правка')).toBeTruthy()
    expect(screen.getByText(`${Math.round(finding.confidence * 100)}%`)).toBeTruthy()
  })

  it('при передаче эксперту показывает причину вместо правки', () => {
    const finding = mockFindings.find((f) => f.resolution.requires_expert)!
    renderCard(finding)
    expect(screen.getByText('Требуется решение эксперта')).toBeTruthy()
    expect(screen.getByText(finding.resolution.reason)).toBeTruthy()
    expect(screen.queryByText('Предложенная правка')).toBeNull()
  })
})
