import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import { mockRun } from '../api/mocks'
import { FindingsPage } from './FindingsPage'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function showPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter><FindingsPage /></MemoryRouter></QueryClientProvider>)
}

it('показывает ошибку сервера при загрузке запусков', async () => {
  vi.spyOn(api, 'listAnalyses').mockRejectedValue(new Error('Сервис недоступен'))
  vi.spyOn(api, 'listDocuments').mockResolvedValue([])
  showPage()
  expect((await screen.findByRole('alert')).textContent).toContain('Сервис недоступен')
})

it('ведёт на загрузку документов, если запусков ещё нет', async () => {
  vi.spyOn(api, 'listAnalyses').mockResolvedValue([])
  vi.spyOn(api, 'listDocuments').mockResolvedValue([])
  showPage()
  expect((await screen.findByRole('link', { name: 'Загрузить документы' })).getAttribute('href')).toBe('/documents')
  expect(screen.getByRole('link', { name: 'Попробовать на примере' }).getAttribute('href')).toBe('/documents')
})

it.each([
  ["[Errno 2] No such file or directory: '/tmp/empty/documents.sample.json'", 'Документы загружены.'],
  ['Ошибка сравнения единиц', 'Ошибка анализа. Ошибка сравнения единиц'],
])('объясняет причину сбоя сравнения: %s', async (error, expected) => {
  const failed = { ...mockRun, status: 'failed' as const, error }
  vi.spyOn(api, 'listAnalyses').mockResolvedValue([failed])
  vi.spyOn(api, 'listDocuments').mockResolvedValue([])
  vi.spyOn(api, 'getAnalysis').mockResolvedValue(failed)
  showPage()
  const message = (await screen.findByRole('alert')).textContent
  expect(message).toContain(expected)
  expect(message).not.toContain('/tmp/empty')
})

it('даёт скачать отчёт в JSON, HTML и DOCX и предупреждает, что это материал для эксперта', async () => {
  const done = { ...mockRun, status: 'done' as const }
  vi.spyOn(api, 'listAnalyses').mockResolvedValue([done])
  vi.spyOn(api, 'listDocuments').mockResolvedValue([])
  vi.spyOn(api, 'getAnalysis').mockResolvedValue(done)
  vi.spyOn(api, 'listFindings').mockResolvedValue([])
  showPage()
  for (const format of ['JSON', 'HTML', 'DOCX']) {
    const link = await screen.findByRole('link', { name: format })
    expect(link.getAttribute('href')).toBe(`/api/analyses/${done.run_id}/export?format=${format.toLowerCase()}`)
  }
  expect(screen.getByText(/Материал для проверки экспертом/)).toBeTruthy()
})

it('собирает черновик редакции в копиях и показывает, куда он записан', async () => {
  const done = { ...mockRun, status: 'done' as const }
  vi.spyOn(api, 'listAnalyses').mockResolvedValue([done])
  vi.spyOn(api, 'listDocuments').mockResolvedValue([])
  vi.spyOn(api, 'getAnalysis').mockResolvedValue(done)
  vi.spyOn(api, 'listFindings').mockResolvedValue([])
  const createDraft = vi.spyOn(api, 'createDraft').mockResolvedValue({
    files: [{
      doc_id: 'DOC-002',
      path: '/data/drafts/RUN-0001/doc2_reglament.согласовано.txt',
      diff_path: '/data/drafts/RUN-0001/doc2_reglament.diff',
    }],
  })
  showPage()
  fireEvent.click(await screen.findByRole('button', { name: 'Собрать черновик редакции' }))
  expect(await screen.findByText('/data/drafts/RUN-0001/doc2_reglament.согласовано.txt')).toBeTruthy()
  expect(createDraft).toHaveBeenCalledWith(done.run_id)
})
