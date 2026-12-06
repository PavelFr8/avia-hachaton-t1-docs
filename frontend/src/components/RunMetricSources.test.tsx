import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import { mockDocuments } from '../api/mocks'
import { RunMetricSources } from './RunMetricSources'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function showSources(runId: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const view = (id: string) => <QueryClientProvider client={client}><RunMetricSources runId={id}/></QueryClientProvider>
  const { rerender } = render(view(runId))
  return (id: string) => rerender(view(id))
}

it('загружает файл и текст только при раскрытии и запрашивает снимок выбранной проверки', async () => {
  const first = { ...mockDocuments[0], file_name: 'Директива.pdf', created_for_testing: false }
  const second = { ...first, file_name: 'Другая директива.pdf', sha256: 'a'.repeat(64) }
  const documents = vi.spyOn(api, 'listDocuments').mockImplementation(async id => id === 'RUN-1' ? [first] : [second])
  const read = vi.spyOn(api, 'getDocumentText').mockImplementation(async (docId, runId) => ({
    doc_id: docId, source_text: runId === 'RUN-1' ? 'Пункт первого документа' : 'Пункт второго документа', clauses: [],
  }))
  const switchRun = showSources('RUN-1')
  expect(documents).not.toHaveBeenCalled()
  fireEvent.click(screen.getByText('Исходные документы'))
  const firstButton = await screen.findByRole('button', { name: 'Открыть текст из проверки: Директива.pdf' })
  expect(read).not.toHaveBeenCalled()
  fireEvent.click(firstButton)
  expect(await screen.findByText('Пункт первого документа')).toBeTruthy()
  expect(read).toHaveBeenCalledWith(first.doc_id, 'RUN-1')
  switchRun('RUN-2')
  expect(screen.queryByText('Пункт первого документа')).toBeNull()
  const secondButton = await screen.findByRole('button', { name: 'Открыть текст из проверки: Другая директива.pdf' })
  expect(secondButton.getAttribute('aria-expanded')).toBe('false')
  fireEvent.click(secondButton)
  expect(await screen.findByText('Пункт второго документа')).toBeTruthy()
  expect(screen.getByText(second.sha256)).toBeTruthy()
  expect(read).toHaveBeenCalledWith(second.doc_id, 'RUN-2')
  expect(documents.mock.calls.map(([id]) => id)).toEqual(['RUN-1', 'RUN-2'])
})

it('сообщает об отсутствии сохранённого текста и позволяет повторить запрос', async () => {
  vi.spyOn(api, 'listDocuments').mockResolvedValue([mockDocuments[0]])
  const read = vi.spyOn(api, 'getDocumentText').mockRejectedValueOnce(new Error('Документ не найден'))
    .mockResolvedValue({ doc_id: mockDocuments[0].doc_id, source_text: 'Восстановленный текст', clauses: [] })
  showSources('RUN-3')
  fireEvent.click(screen.getByText('Исходные документы'))
  fireEvent.click(await screen.findByRole('button', { name: /Открыть текст из проверки/ }))
  expect((await screen.findByRole('alert')).textContent).toContain('Документ не найден')
  fireEvent.click(screen.getByRole('button', { name: 'Повторить' }))
  expect(await screen.findByText('Восстановленный текст')).toBeTruthy()
  expect(read.mock.calls.map(([, id]) => id)).toEqual(['RUN-3', 'RUN-3'])
})

it('показывает предупреждение разбора из снимка пустого скана', async () => {
  const warning = 'Страница 1: не удалось распознать текст, нужна проверка человеком'
  vi.spyOn(api, 'listDocuments').mockResolvedValue([{ ...mockDocuments[0], warnings: [warning] }])
  vi.spyOn(api, 'getDocumentText').mockResolvedValue({ doc_id: mockDocuments[0].doc_id, source_text: '', clauses: [] })
  showSources('RUN-4')
  fireEvent.click(screen.getByText('Исходные документы'))
  fireEvent.click(await screen.findByRole('button', { name: /Открыть текст из проверки/ }))
  expect(await screen.findByText('В снимке нет извлечённого текста.')).toBeTruthy()
  expect(screen.getByText(warning)).toBeTruthy()
})
