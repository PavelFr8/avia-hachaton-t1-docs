import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { mockAdminMetrics } from '../api/mocks'
import { AdminPage } from './AdminPage'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('показывает актуальный запуск и отсутствие измерений качества', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({
    ...mockAdminMetrics, run_id: 'RUN-0077', quality: [],
  })))
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={queries}><MemoryRouter><AdminPage /></MemoryRouter></QueryClientProvider>)
  const run = await screen.findByRole('link', { name: 'Открыть результаты RUN-0077' })
  expect(run.getAttribute('href')).toBe('/findings?run=RUN-0077')
  expect(screen.getByText('Оценка на размеченных данных ещё не выполнена.')).toBeTruthy()
})
