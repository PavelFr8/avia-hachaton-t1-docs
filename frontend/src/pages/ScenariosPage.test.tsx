
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { App } from '../App'
import { api } from '../api/client'
import { mockDocuments } from '../api/mocks'
import type { AnalysisRun } from '../api/types'

const done: AnalysisRun = {
  run_id: 'RUN-0040',
  status: 'done',
  created_at: '2026-12-05T07:00:00Z',
  analysis_date: '2026-12-05',
  llm_mode: 'off',
  doc_ids: ['DOC-200', 'DOC-201'],
  findings_by_verdict: { conflict: 5, compatible: 2 },
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function open(path: string, mode: AnalysisRun['llm_mode'] = 'off') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  vi.spyOn(api, 'getHealth').mockResolvedValue({ status: 'ok', contract_version: '1.0', llm_mode: mode })
  vi.spyOn(api, 'listAnalyses').mockResolvedValue([])
  vi.spyOn(api, 'listDocuments').mockResolvedValue([])
  render(<QueryClientProvider client={client}>
    <MemoryRouter initialEntries={[path]}><App /></MemoryRouter>
  </QueryClientProvider>)
}

it('с главной открывает каталог, показывает файлы и запускает только выбранный набор', async () => {
  const upload = vi.spyOn(api, 'uploadDocuments').mockResolvedValue(
    done.doc_ids.map(doc_id => ({ ...mockDocuments[0], doc_id })),
  )
  const start = vi.spyOn(api, 'startAnalysis').mockResolvedValue({ ...done, status: 'queued' })
  vi.spyOn(api, 'getAnalysis').mockResolvedValue(done)
  open('/', 'online')
  fireEvent.click(within(screen.getByRole('main')).getByRole('link', { name: 'Тестовые прогоны' }))
  expect(screen.getByRole('heading', { name: 'Тестовые прогоны' })).toBeTruthy()
  expect(screen.getByText('demo1_normativ.txt')).toBeTruthy()
  expect(upload).not.toHaveBeenCalled()

  fireEvent.click(screen.getByRole('button', { name: 'Запустить сценарий' }))
  const results = await screen.findByRole('link', { name: 'Открыть результаты' })
  expect(results.getAttribute('href')).toBe('/findings?run=RUN-0040&scenario=quick')
  expect(upload.mock.calls[0][0].map(file => file.name)).toEqual([
    'demo1_normativ.txt', 'demo2_reglament.txt',
  ])
  expect(start).toHaveBeenCalledExactlyOnceWith({ llm_mode: 'online', doc_ids: done.doc_ids })
  expect(screen.getByText(/LLM в этом прогоне · off/)).toBeTruthy()
})

it('выбор другого сценария меняет входные файлы и не показывает предыдущий прогон', async () => {
  vi.spyOn(api, 'getAnalysis').mockResolvedValue(done)
  const upload = vi.spyOn(api, 'uploadDocuments').mockResolvedValue(
    Array.from({ length: 5 }, (_, i) => ({ ...mockDocuments[0], doc_id: 'DOC-B' + i })),
  )
  const start = vi.spyOn(api, 'startAnalysis').mockResolvedValue({ ...done, run_id: 'RUN-0041', status: 'queued' })
  open('/scenarios?scenario=quick&run=RUN-0040')
  await screen.findByRole('link', { name: 'Открыть результаты' })
  fireEvent.click(screen.getByRole('radio', { name: /Допуски шасси и ресурс редуктора/ }))
  expect(screen.queryByRole('link', { name: 'Открыть результаты' })).toBeNull()
  expect(screen.getByText('b1_normy_shassi.txt')).toBeTruthy()
  expect(screen.queryByText('demo1_normativ.txt')).toBeNull()
  expect(upload).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Запустить сценарий' }))
  await vi.waitFor(() => expect(start).toHaveBeenCalledExactlyOnceWith({
    llm_mode: 'off', doc_ids: ['DOC-B0', 'DOC-B1', 'DOC-B2', 'DOC-B3', 'DOC-B4'],
  }))
  expect(upload.mock.calls[0][0].map(file => file.name)).toEqual([
    'b1_normy_shassi.txt', 'b2_sto_reduktor_red3.txt', 'b3_sto_reduktor_red2.txt',
    'b4_reglament_bazy.txt', 'b5_reglament_ceha.txt',
  ])
})

it('после ошибки загрузки оставляет выбранный сценарий и разрешает повторить запуск', async () => {
  vi.spyOn(api, 'uploadDocuments')
    .mockRejectedValueOnce(new Error('Сервис недоступен'))
    .mockResolvedValue(done.doc_ids.map(doc_id => ({ ...mockDocuments[0], doc_id })))
  const start = vi.spyOn(api, 'startAnalysis').mockResolvedValue(done)
  vi.spyOn(api, 'getAnalysis').mockResolvedValue(done)
  open('/scenarios')
  fireEvent.click(screen.getByRole('button', { name: 'Запустить сценарий' }))
  expect((await screen.findByRole('alert')).textContent).toContain('Сервис недоступен')
  expect(start).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Запустить сценарий' }))
  expect(await screen.findByRole('link', { name: 'Открыть результаты' })).toBeTruthy()
})
