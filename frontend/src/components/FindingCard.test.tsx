import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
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

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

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

  it('показывает значение и дату редакции рядом с каждой цитатой', () => {
    const finding = mockFindings.find((f) => f.claim_a.value && f.claim_b.value)!
    renderCard(finding)
    for (const claim of [finding.claim_a, finding.claim_b]) {
      const source = within(screen.getByText(claim.span.quote).closest('figure')!)
      expect(source.getByText(claim.value!.raw)).toBeTruthy()
      expect(source.getByText(documents[claim.doc_id].file_name)).toBeTruthy()
      const date = documents[claim.doc_id].version_date!
      expect(source.getByText(date.split('-').reverse().join('.')).getAttribute('datetime')).toBe(date)
    }
  })

  it('указывает источник варианта, выбранного анализатором', () => {
    const finding = mockFindings.find((f) => f.resolution.winner_claim_id)!
    renderCard(finding)
    const source = screen.getByText('Выбранный вариант').closest('figure')!
    const winning = [finding.claim_a, finding.claim_b].find(
      (claim) => claim.claim_id === finding.resolution.winner_claim_id,
    )!
    expect(within(source).getByText(winning.span.quote)).toBeTruthy()
  })

  it('сохраняет выбор только по нажатию и оставляет повторную попытку после ошибки', async () => {
    const finding = mockFindings.find((f) => f.proposal && !f.resolution.requires_expert && !f.decision)!
    const decide = vi.spyOn(api, 'decide').mockRejectedValueOnce(new Error('Сеть недоступна'))
    decide.mockResolvedValueOnce({
      decision_id: 'DEC-0010', finding_id: finding.finding_id, run_id: finding.run_id,
      user: 'expert', at: '2026-12-05T10:00:00Z', action: 'reject',
    })
    renderCard(finding)
    expect(decide).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Отклонить' }))
    expect((await screen.findByRole('alert')).textContent).toContain('Сеть недоступна')
    fireEvent.click(screen.getByRole('button', { name: 'Отклонить' }))
    expect(await screen.findByText('Отклонено')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Принять' })).toBeNull()
    expect(decide).toHaveBeenLastCalledWith(finding.run_id, finding.finding_id, {
      action: 'reject', user: 'expert',
    })
  })

  it('для ручного разбора запрашивает текст решения', async () => {
    const finding = mockFindings.find((f) => f.resolution.requires_expert)!
    const decide = vi.spyOn(api, 'decide').mockResolvedValue({
      decision_id: 'DEC-0011', finding_id: finding.finding_id, run_id: finding.run_id,
      user: 'expert', at: '2026-12-05T10:00:00Z', action: 'edit', final_text: 'Сверить акт.',
    })
    renderCard(finding)
    expect(screen.queryByRole('button', { name: 'Принять' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Записать решение' }))
    const field = screen.getByRole('textbox', { name: 'Текст решения' })
    fireEvent.change(field, { target: { value: 'Сверить акт.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Сохранить решение' }))
    expect(await screen.findByText('Решение сохранено')).toBeTruthy()
    expect(decide).toHaveBeenCalledWith(finding.run_id, finding.finding_id, {
      action: 'edit', user: 'expert', final_text: 'Сверить акт.',
    })
  })
})
