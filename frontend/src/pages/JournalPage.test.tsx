import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import type { Decision } from '../api/types'
import { JournalPage } from './JournalPage'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function showPage(path = '/journal') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><JournalPage /></MemoryRouter></QueryClientProvider>)
}

const edited: Decision = {
  decision_id: 'DEC-0002',
  run_id: 'RUN-0001',
  finding_id: 'FND-0007',
  action: 'edit',
  user: 'expert',
  final_text: 'В РТО-95-04 п. 3.1 указать «не более 0,5 мм».',
  comment: 'по НТО-01',
  original_text: 'В РТО-95-04 п. 3.1 заменить «0,8 мм» на «0,5 мм».',
  at: '2026-12-06T11:05:00+03:00',
}

it('показывает записи журнала: кто, когда, что решил, было и стало', async () => {
  vi.spyOn(api, 'listDecisions').mockResolvedValue([edited])
  showPage()
  const row = (await screen.findByText('FND-0007')).closest('tr')!
  const cells = within(row)
  expect(cells.getByText('Изменено')).toBeTruthy()
  expect(cells.getByText('expert')).toBeTruthy()
  expect(cells.getByText(edited.original_text!)).toBeTruthy()
  expect(cells.getByText(edited.final_text!)).toBeTruthy()
  expect(cells.getByText('по НТО-01')).toBeTruthy()
  expect(within(row).getByRole('link', { name: 'FND-0007' }).getAttribute('href')).toBe(
    '/findings?run=RUN-0001&finding=FND-0007',
  )
})

it('говорит, что решений пока нет', async () => {
  vi.spyOn(api, 'listDecisions').mockResolvedValue([])
  showPage()
  expect(await screen.findByText(/Решений пока нет/)).toBeTruthy()
})

it('показывает ошибку загрузки журнала', async () => {
  vi.spyOn(api, 'listDecisions').mockRejectedValue(new Error('Сервис недоступен'))
  showPage()
  expect((await screen.findByRole('alert')).textContent).toContain('Сервис недоступен')
})

it('при переходе из метрик запрашивает журнал указанного запуска', async () => {
  const request = vi.spyOn(api, 'listDecisions').mockResolvedValue([edited])
  showPage('/journal?run=RUN-0001')
  expect(await screen.findByText(edited.finding_id)).toBeTruthy()
  expect(request).toHaveBeenCalledWith(edited.run_id)
  expect(screen.getByRole('link', { name: 'Все решения' }).getAttribute('href')).toBe('/journal')
})
