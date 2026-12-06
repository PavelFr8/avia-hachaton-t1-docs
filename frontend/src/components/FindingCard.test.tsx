import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import { mockDocuments, mockFindings } from '../api/mocks'
import type { Finding } from '../api/types'
import { FindingCard } from './FindingCard'

function quoteNode(text: string) {
  return screen.getByText((_content, node) => node?.tagName === 'BLOCKQUOTE' && node.textContent === text)
}

const documents = Object.fromEntries(mockDocuments.map((d) => [d.doc_id, d]))

function renderCard(finding: Finding) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <FindingCard finding={finding} documents={documents} />
    </QueryClientProvider>,
  )
}

/** Режим «С контекстом»: файл, пункт и цитата под каждым значением. */
function renderCardWithContext(finding: Finding) {
  renderCard(finding)
  fireEvent.click(screen.getByRole('button', { name: 'С контекстом' }))
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('карточка находки', () => {
  it('по умолчанию открывается в кратком режиме без цитат и мелких подписей', () => {
    const finding = mockFindings.find(f => f.claim_a.span.quote && f.claim_b.span.quote)!
    renderCard(finding)
    expect(screen.getByRole('button', { name: 'Кратко' }).getAttribute('aria-pressed')).toBe('true')
    expect(document.querySelector('.rv-sheet blockquote')).toBeNull()
    expect(screen.queryByText('Исходные файлы сохраняются без изменений.')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'С контекстом' }))
    expect(document.querySelectorAll('.rv-sheet blockquote')).toHaveLength(2)
  })


  it('показывает файлы, пункты, обе цитаты, правило и правку', () => {
    const finding = mockFindings.find((f) => f.proposal && !f.resolution.requires_expert)!
    renderCardWithContext(finding)
    for (const claim of [finding.claim_a, finding.claim_b]) {
      expect(screen.getAllByText(documents[claim.doc_id].file_name).length).toBeGreaterThan(0)
      expect(quoteNode(claim.span.quote)).toBeTruthy()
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
    expect(screen.queryByText('Источник выбранной формулировки')).toBeNull()
  })

  it('показывает точную замену, её адрес, источник формулировки и отдельное основание', () => {
    const finding = { ...mockFindings[0], decision: null }
    const proposal = finding.proposal!
    const winner = [finding.claim_a, finding.claim_b].find(claim => claim.claim_id === finding.resolution.winner_claim_id)!
    renderCard(finding)
    const review = within(screen.getByRole('region', { name: 'Решение' }))
    expect(review.getByText('Где изменить').nextElementSibling?.textContent)
      .toBe(documents[proposal.target_doc_id].file_name + ' · п. ' + proposal.target_clause)
    expect(review.getByText('Заменить').nextElementSibling?.textContent).toBe(proposal.replace_from)
    expect(review.getByText('На').nextElementSibling?.textContent).toBe(proposal.replace_to)
    expect(review.getByText('Источник выбранной формулировки').nextElementSibling?.textContent)
      .toBe(documents[winner.doc_id].file_name + ' · ' + winner.span.clause_label)
    expect(review.getByText('Основание выбора').nextElementSibling?.textContent).toBe(finding.resolution.reason)
  })

  it('показывает значение и дату редакции рядом с каждой цитатой', () => {
    const finding = mockFindings.find((f) => f.claim_a.value && f.claim_b.value)!
    renderCardWithContext(finding)
    for (const claim of [finding.claim_a, finding.claim_b]) {
      const source = within(quoteNode(claim.span.quote).closest('figure')!)
      expect(source.getByText(claim.value!.raw, { selector: 'strong' })).toBeTruthy()
      expect(source.getByText(documents[claim.doc_id].file_name)).toBeTruthy()
      const date = documents[claim.doc_id].version_date!
      expect(source.getByText(date.split('-').reverse().join('.')).getAttribute('datetime')).toBe(date)
    }
  })

  it('указывает источник варианта, выбранного анализатором', () => {
    const finding = mockFindings.find((f) => f.resolution.winner_claim_id)!
    renderCardWithContext(finding)
    const source = screen.getByText('Выбранный вариант').closest('figure')!
    const winning = [finding.claim_a, finding.claim_b].find(
      (claim) => claim.claim_id === finding.resolution.winner_claim_id,
    )!
    expect(within(source).getByText((_content, node) => node?.tagName === 'BLOCKQUOTE' && node.textContent === winning.span.quote)).toBeTruthy()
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

it('открывает весь исходный документ и выделяет только диапазон найденной цитаты', async () => {
  const finding = structuredClone(mockFindings[0])
  const span = finding.claim_a.span
  const prefix = '😀 Первая строка\n'
  span.start = [...prefix].length
  span.end = span.start + [...span.quote].length
  const full = prefix + span.quote + '\nКонец'
  const read = vi.spyOn(api, 'getDocumentText').mockResolvedValue({
    doc_id: span.doc_id, source_text: full, clauses: [],
  })
  renderCard(finding)
  expect(read).not.toHaveBeenCalled()
  fireEvent.click(screen.getAllByRole('button', { name: /Открыть источник/ })[0])
  const dialog = await screen.findByRole('dialog')
  const excerpt = await within(dialog).findByText(span.quote, { selector: 'mark' })
  expect(excerpt.parentElement!.textContent).toBe(full)
  expect(read).toHaveBeenCalledWith(span.doc_id, finding.run_id)
})

it('сохраняет выбор другого источника как ручное решение только после подтверждения', async () => {
  const finding = mockFindings.find(f => f.proposal && !f.decision && f.resolution.winner_claim_id)!
  const other = [finding.claim_a, finding.claim_b].find(c => c.claim_id !== finding.resolution.winner_claim_id)!
  const decide = vi.spyOn(api, 'decide').mockResolvedValue({
    decision_id: 'DEC-0012', finding_id: finding.finding_id, run_id: finding.run_id,
    user: 'expert', at: '2026-12-05T10:00:00Z', action: 'edit',
  })
  renderCard(finding)
  fireEvent.click(screen.getByRole('radio', { name: 'Выбрать вариант из ' + documents[other.doc_id].file_name }))
  expect(decide).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Сохранить решение' }))
  expect(await screen.findByText('Решение сохранено')).toBeTruthy()
  expect(decide).toHaveBeenCalledWith(finding.run_id, finding.finding_id, {
    action: 'edit', user: 'expert', final_text: expect.stringContaining(other.span.quote),
  })
})

it('горячая клавиша выбора меняет предпросмотр, подтверждение остаётся отдельным действием', async () => {
  const finding = mockFindings.find(f => f.proposal && !f.decision && f.resolution.winner_claim_id)!
  const otherIndex = finding.claim_a.claim_id === finding.resolution.winner_claim_id ? 1 : 0
  const decide = vi.spyOn(api, 'decide').mockResolvedValue({
    decision_id: 'DEC-0013', finding_id: finding.finding_id, run_id: finding.run_id,
    user: 'expert', at: '2026-12-05T10:00:00Z', action: 'edit',
  })
  renderCard(finding)
  fireEvent.keyDown(window, { key: String(otherIndex + 1) })
  expect((screen.getAllByRole('radio')[otherIndex] as HTMLInputElement).checked).toBe(true)
  expect(decide).not.toHaveBeenCalled()
  fireEvent.keyDown(window, { key: 'Enter', ctrlKey: true })
  expect(await screen.findByText('Решение сохранено')).toBeTruthy()
})

describe('рекомендация эксперту', () => {
  const expert = mockFindings.find((f) => f.resolution.requires_expert && !f.decision)!
  const stricter: Finding = {
    ...expert,
    verdict: 'conflict',
    recommendation: {
      basis: 'stricter',
      claim_ids: [expert.claim_b.claim_id],
      text: 'Рекомендуем более строгое требование «не более 0,5 мм»: при нём выполняется и второе требование.',
      text_source: 'template',
      proposal: {
        text: 'В п. 3.1 заменить «не более 0,8 мм» на «не более 0,5 мм».',
        target_doc_id: expert.claim_a.doc_id,
        target_clause: '3.1',
        replace_from: 'не более 0,8 мм',
        replace_to: 'не более 0,5 мм',
        source: 'template',
      },
    },
  }

  it('показывает подсказку и отмечает рекомендуемый вариант, ничего не сохраняя', () => {
    const decide = vi.spyOn(api, 'decide')
    renderCardWithContext(stricter)
    const note = screen.getByRole('note', { name: 'Рекомендация' })
    expect(within(note).getByText(stricter.recommendation!.text)).toBeTruthy()
    expect(within(note).getByText(/подсказка, решение за экспертом/i)).toBeTruthy()
    expect(within(note).queryByText(/текст: модель/)).toBeNull()
    const marked = screen.getAllByText('Рекомендуется').map(label => label.closest('figure'))
    expect(marked).toHaveLength(1)
    expect(marked[0]!.querySelector('blockquote')!.textContent).toBe(expert.claim_b.span.quote)
    expect(screen.getAllByRole('radio').every(radio => !(radio as HTMLInputElement).checked)).toBe(true)
    expect(decide).not.toHaveBeenCalled()
  })

  it('«Принять рекомендацию» сохраняет правку из рекомендации', async () => {
    const decide = vi.spyOn(api, 'decide').mockResolvedValue({
      decision_id: 'DEC-0020', finding_id: expert.finding_id, run_id: expert.run_id,
      user: 'expert', at: '2026-12-06T10:00:00Z', action: 'edit', final_text: stricter.recommendation!.proposal!.text,
    })
    renderCard(stricter)
    fireEvent.click(screen.getByRole('button', { name: /Принять рекомендацию/ }))
    expect(await screen.findByText('Решение сохранено')).toBeTruthy()
    expect(decide).toHaveBeenCalledWith(expert.run_id, expert.finding_id, {
      action: 'edit', user: 'expert', final_text: stricter.recommendation!.proposal!.text,
    })
  })

  it('для «что наступит раньше» отмечает оба варианта и сохраняет текст рекомендации', async () => {
    const both: Finding = {
      ...expert,
      verdict: 'insufficient_data',
      recommendation: {
        basis: 'earliest_of_both',
        claim_ids: [expert.claim_a.claim_id, expert.claim_b.claim_id],
        text: 'Рекомендуем применять оба условия — что наступит раньше.',
        text_source: 'llm',
        proposal: null,
      },
    }
    const decide = vi.spyOn(api, 'decide').mockResolvedValue({
      decision_id: 'DEC-0021', finding_id: expert.finding_id, run_id: expert.run_id,
      user: 'expert', at: '2026-12-06T10:00:00Z', action: 'edit', final_text: both.recommendation!.text,
    })
    renderCard(both)
    expect(screen.getAllByText('Рекомендуется')).toHaveLength(2)
    expect(screen.getByText(/текст: модель/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Принять рекомендацию/ }))
    expect(await screen.findByText('Решение сохранено')).toBeTruthy()
    expect(decide).toHaveBeenCalledWith(expert.run_id, expert.finding_id, {
      action: 'edit', user: 'expert', final_text: both.recommendation!.text,
    })
  })

  it('при нехватке данных эксперт может выбрать один из вариантов', async () => {
    const insufficient: Finding = { ...expert, verdict: 'insufficient_data', recommendation: null }
    const decide = vi.spyOn(api, 'decide').mockResolvedValue({
      decision_id: 'DEC-0022', finding_id: expert.finding_id, run_id: expert.run_id,
      user: 'expert', at: '2026-12-06T10:00:00Z', action: 'edit', final_text: 'x',
    })
    renderCard(insufficient)
    const radios = screen.getAllByRole('radio') as HTMLInputElement[]
    expect(radios).toHaveLength(2)
    expect(radios.every(radio => !radio.checked)).toBe(true)
    expect(screen.queryByRole('button', { name: /Принять рекомендацию/ })).toBeNull()
    fireEvent.click(radios[0])
    fireEvent.click(screen.getByRole('button', { name: /Сохранить решение/ }))
    expect(await screen.findByText('Решение сохранено')).toBeTruthy()
    const fileName = documents[expert.claim_a.doc_id].file_name
    expect(decide).toHaveBeenCalledWith(expert.run_id, expert.finding_id, {
      action: 'edit', user: 'expert', final_text: `Принять формулировку из ${fileName}, ${expert.claim_a.span.clause_label}: «${expert.claim_a.span.quote}».`,
    })
  })
})

it('не показывает цифры горячих клавиш на вариантах и кнопке решения', () => {
  const finding = mockFindings.find(f => f.proposal && !f.decision && f.resolution.winner_claim_id)!
  renderCard(finding)
  const hints = Array.from(document.querySelectorAll('kbd'), node => node.textContent)
  expect(hints.filter(text => /^\d$/.test(text ?? ''))).toEqual([])
})

it('вариант выбирается кликом по шапке листа с именем файла', () => {
  const finding = mockFindings.find(f => f.proposal && !f.decision && f.resolution.winner_claim_id)!
  const other = [finding.claim_a, finding.claim_b].find(c => c.claim_id !== finding.resolution.winner_claim_id)!
  const fileName = documents[other.doc_id].file_name
  renderCardWithContext(finding)
  const sheet = screen.getAllByTestId('quote').find(node => within(node).queryByText(fileName))!
  fireEvent.click(within(sheet).getByText(fileName))
  expect((screen.getByRole('radio', { name: 'Выбрать вариант из ' + fileName }) as HTMLInputElement).checked).toBe(true)
})

it('в режиме «Кратко» на листах только значения, без файла и пункта', () => {
  const finding = mockFindings.find(f => f.proposal && !f.decision && f.resolution.winner_claim_id)!
  renderCard(finding)
  fireEvent.click(screen.getByRole('button', { name: 'Кратко' }))
  for (const [index, sheet] of screen.getAllByTestId('quote').entries()) {
    const claim = index ? finding.claim_b : finding.claim_a
    expect(within(sheet).queryByText(documents[claim.doc_id].file_name)).toBeNull()
    expect(within(sheet).queryByText(claim.span.clause_label, { exact: false })).toBeNull()
  }
  fireEvent.click(screen.getByRole('button', { name: 'С контекстом' }))
  expect(within(screen.getAllByTestId('quote')[0]).getByText(documents[finding.claim_a.doc_id].file_name)).toBeTruthy()
})
