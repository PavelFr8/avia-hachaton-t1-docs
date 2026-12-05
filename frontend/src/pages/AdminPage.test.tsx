import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import { mockAdminMetrics } from '../api/mocks'
import { AdminPage } from './AdminPage'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function showPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter><AdminPage /></MemoryRouter></QueryClientProvider>)
}

it('показывает качество на set_A и set_B с порогом приёмки', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue(mockAdminMetrics)
  showPage()
  const setA = (await screen.findByRole('region', { name: 'Качество на set_A' }))
  expect(within(setA).getByText('Precision').nextElementSibling?.textContent).toBe('1,00')
  const setB = screen.getByRole('region', { name: 'Качество на set_B' })
  expect(within(setB).getAllByText(/порог 0,8/).length).toBeGreaterThan(0)
})

it('показывает конвейер, LLM и решения последнего запуска', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue(mockAdminMetrics)
  showPage()
  expect(await screen.findByRole('region', { name: 'Конвейер' })).toBeTruthy()
  expect(screen.getByRole('region', { name: 'LLM' })).toBeTruthy()
  expect(screen.getByRole('region', { name: 'Решения эксперта' })).toBeTruthy()
})

it('подсказывает запустить make eval, если метрик качества нет', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({ ...mockAdminMetrics, quality: [] })
  showPage()
  expect(await screen.findByText(/make eval/)).toBeTruthy()
})

it('показывает актуальный запуск и отсутствие измерений качества', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({
    ...mockAdminMetrics, run_id: 'RUN-0077', quality: [],
  })
  showPage()
  const run = await screen.findByRole('link', { name: 'Открыть результаты RUN-0077' })
  expect(run.getAttribute('href')).toBe('/findings?run=RUN-0077')
  expect(screen.getByText('Оценка на размеченных данных ещё не выполнена.')).toBeTruthy()
})
