import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import { mockAdminMetrics } from '../api/mocks'
import { AdminPage } from './AdminPage'
import timings from '../../../eval/checkpoint/txt-timings.json'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function showPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter><AdminPage /></MemoryRouter></QueryClientProvider>)
}

it('показывает раздельно точность и полноту на регрессионном наборе', async () => {
  const report = mockAdminMetrics.quality[0]
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({
    ...mockAdminMetrics,
    quality: [{ ...report, overall: { type: null, tp: 3, fp: 1, fn: 2, precision: 0.75, recall: 0.6, f1: 0.6667 } }],
  })
  showPage()
  const regression = await screen.findByRole('region', { name: 'Регрессионные тесты на синтетике' })
  const scores = within(regression)
  expect(scores.getByText('set_A')).toBeTruthy()
  expect(scores.getByText('75 %', { selector: 'strong' })).toBeTruthy()
  expect(scores.getByText('3 из 4 выданных')).toBeTruthy()
  expect(scores.getByText('60 %', { selector: 'strong' })).toBeTruthy()
  expect(scores.getByText('3 из 5 эталонных')).toBeTruthy()
})

it('показывает долю по размеченным случаям каждого корпуса, наблюдения и границы оценки', async () => {
  const dataset = {
    id: 'public-a', dataset: 'Выборка авиационных правил', documents: 4, pages: 28, gold_sha256: 'a'.repeat(64),
    scope: 'Эксперт разметил четыре ссылки в отдельных пунктах.',
    measures: [
      { label: 'Найденные ссылки', matched: 3, total: 4, description: 'Сверены конкретные пункты в обеих редакциях.' },
      { label: 'Среди отмен', matched: 0, total: 2, description: 'Совпадение ссылки и пункта об отмене.' },
      { label: 'Чистые сканы', matched: 0, total: 0, description: 'Страницы без текстового слоя.' },
    ],
    examples: [{ label: 'Редакция 2', expected: 'Явная ссылка на изменение', observed: 'Выдана прежняя редакция' }],
  }
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({
    ...mockAdminMetrics, quality: [], evidence: { evaluated_at: '2026-12-06T10:00:00Z', revision: '777aaaa', llm_mode: 'off',
      datasets: [dataset, { ...dataset, id: 'public-b', dataset: 'Другой комплект', measures: [], examples: [] }] },
  })
  showPage()
  const study = await screen.findByRole('region', { name: dataset.dataset })
  expect(within(study).getByText(dataset.scope)).toBeTruthy()
  expect(within(study).getByText('3 из 4')).toBeTruthy()
  expect(within(study).getByText('75 %', { selector: 'strong' })).toBeTruthy()
  expect(within(study).getByText('0 %', { selector: 'strong' })).toBeTruthy()
  expect(within(study).getByText('Нет наблюдений')).toBeTruthy()
  expect(within(study).getByText(dataset.examples[0].observed)).toBeTruthy()
  expect(screen.getByRole('region', { name: 'Другой комплект' })).toBeTruthy()
  expect(screen.getByText('777aaaa')).toBeTruthy()
})

it('показывает отсутствие оценок на реальных документах отдельно от регрессии', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({ ...mockAdminMetrics, evidence: null })
  showPage()
  expect(await screen.findByText('Результаты проверки на реальных документах пока недоступны.')).toBeTruthy()
  expect(screen.getByText('set_A')).toBeTruthy()
})

it('показывает конвейер, LLM и решения последнего запуска', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue(mockAdminMetrics)
  showPage()
  expect(await screen.findByRole('region', { name: 'Конвейер' })).toBeTruthy()
  expect(screen.getByRole('region', { name: 'LLM' })).toBeTruthy()
  expect(screen.getByRole('region', { name: 'Решения эксперта' })).toBeTruthy()
})

it('показывает медиану и границы по всем семи замерам каждого размера загрузки', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue(mockAdminMetrics)
  showPage()
  const speed = within(await screen.findByRole('region', { name: 'Время обработки TXT' }))
  expect(screen.getByRole('link', { name: 'Скорость' }).getAttribute('href')).toBe('#speed')
  expect(speed.getByText('28 замеров')).toBeTruthy()
  const ms = (value: number) => value.toLocaleString('ru-RU', { minimumFractionDigits: 1, maximumFractionDigits: 1 })
  for (const files of [2, 5, 10, 16]) {
    const times = timings.runs.filter(run => run.files === files).map(run => run.total_ms).sort((a, b) => a - b)
    expect(times.length).toBe(7)
    const row = speed.getByText(String(files), { selector: 'dt' }).parentElement!
    expect(within(row).getByText(ms(times[3]) + ' мс')).toBeTruthy()
    expect(within(row).getByText(ms(times[0]) + '–' + ms(times[6]) + ' мс')).toBeTruthy()
  }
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
  expect(screen.getByText(/Для оценки синтетических наборов/)).toBeTruthy()
})

it('считает точность и полноту по четырём исходам контрольных пар', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({
    ...mockAdminMetrics, evidence: null, quality: [], controlled: {
      dataset: 'Контрольные пары', scope: 'Изолированные проверки одного требования.',
      evaluated_at: '2026-12-06T10:00:00Z', revision: '777aaaa', positives: 5, negatives: 3, tp: 3, fn: 2, fp: 1, tn: 2,
    },
  })
  showPage()
  const controlled = within(await screen.findByRole('region', { name: 'Проверка обнаружения противоречий' }))
  expect(controlled.getByText('75 %', { selector: 'strong' })).toBeTruthy()
  expect(controlled.getByText('60 %', { selector: 'strong' })).toBeTruthy()
  const matrix = within(controlled.getByRole('table', { name: 'Исходы контрольных пар' }))
  expect(matrix.getByRole('row', { name: /Есть конфликт/ }).textContent).toBe('Есть конфликт32')
  expect(matrix.getByRole('row', { name: /Нет конфликта/ }).textContent).toBe('Нет конфликта12')
})

it('не делит на ноль, если на контрольных парах не было положительных примеров', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({
    ...mockAdminMetrics, evidence: null, quality: [], controlled: {
      dataset: 'Контрольные пары', scope: 'Отрицательные примеры.',
      evaluated_at: '2026-12-06T10:00:00Z', revision: '777aaaa', positives: 0, negatives: 2, tp: 0, fn: 0, fp: 1, tn: 1,
    },
  })
  showPage()
  const controlled = within(await screen.findByRole('region', { name: 'Проверка обнаружения противоречий' }))
  expect(controlled.getByText('0 %', { selector: 'strong' })).toBeTruthy()
  expect(controlled.getByText('Нет наблюдений')).toBeTruthy()
})
