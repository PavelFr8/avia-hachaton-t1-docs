import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { mockDocuments } from '../api/mocks'
import { DocumentsPage } from './DocumentsPage'

function FindingsLocation() {
  const location = useLocation()
  return <h1>{location.pathname}{location.search}</h1>
}

function showPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/documents']}>
        <Routes>
          <Route path="/documents" element={<DocumentsPage />} />
          <Route path="/findings" element={<FindingsLocation />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('загружает пару TXT, показывает дословный текст каждого и анализирует выбранный комплект', async () => {
  const existing = { ...mockDocuments[0], doc_id: 'DOC-010', file_name: 'архив.txt' }
  const pair = ['september', 'october'].map((name, i) => ({
    ...existing, doc_id: `DOC-00${i + 1}`, file_name: `${name}.txt`,
  }))
  const contents = ['4.2.1 Осмотр каждые 12 месяцев.', '7.1.1 Осмотр каждые 24 месяца.']
  let documents = [existing]
  let analysis: unknown
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === '/api/health') return Response.json({ llm_mode: 'off' })
    if (url === '/api/documents' && init?.method === 'POST') {
      expect((init.body as FormData).getAll('files').map(f => (f as File).name)).toEqual(pair.map(d => d.file_name))
      documents = [existing, ...pair]
      return Response.json(pair, { status: 201 })
    }
    if (url === '/api/documents') return Response.json(documents)
    const index = pair.findIndex(d => url === `/api/documents/${d.doc_id}/text`)
    if (index >= 0) return Response.json({ doc_id: pair[index].doc_id, source_text: contents[index], clauses: [] })
    if (url === '/api/analyses' && init?.method === 'POST') {
      analysis = JSON.parse(String(init.body))
      return Response.json({ run_id: 'RUN-0031', status: 'queued' }, { status: 202 })
    }
    if (url === '/api/analyses/RUN-0031') return Response.json({ run_id: 'RUN-0031', status: 'done' })
    throw new Error(`Неожиданный запрос ${url}`)
  })
  vi.stubGlobal('fetch', fetchMock)
  showPage()
  await screen.findByText(existing.file_name)
  fireEvent.change(screen.getByLabelText('Выберите файлы набора'), {
    target: { files: pair.map((d, i) => new File([contents[i]], d.file_name, { type: 'text/plain' })) },
  })
  for (const [i, doc] of pair.entries()) {
    fireEvent.click(await screen.findByRole('button', { name: `Открыть текст ${doc.file_name}` }))
    expect(await screen.findByText(contents[i])).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Закрыть текст' }))
  }
  fireEvent.click(screen.getByRole('button', { name: 'Запустить анализ (2)' }))
  expect(await screen.findByRole('heading', { name: '/findings?run=RUN-0031' })).toBeTruthy()
  expect(analysis).toEqual({ llm_mode: 'off', doc_ids: pair.map(d => d.doc_id) })
})

it('различает ошибку загрузки списка и пустой комплект', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => url === '/api/documents'
    ? Response.json({ detail: 'Сервис временно недоступен' }, { status: 503 })
    : Response.json({ llm_mode: 'off' })))
  showPage()
  await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('Сервис временно недоступен'))
  expect(screen.queryByText('Документов пока нет.')).toBeNull()
})

it.each(['txt', 'md'])('перетаскивание пяти файлов .%s добавляет все документы в комплект проверки', async (extension) => {
  let documents: typeof mockDocuments = []
  const names = ['нормы', 'приказ', 'новая редакция', 'стандарт', 'регламент'].map(name => name + '.' + extension)
  const files = names.map(name => new File(['1.1 **Тестовый пункт**'], name))
  const upload = vi.fn()
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (url === '/api/health') return Response.json({ llm_mode: 'off' })
    if (url === '/api/documents' && init?.method === 'POST') {
      const entries = (init.body as FormData).getAll('files') as File[]
      upload(entries)
      documents = entries.map((file, i) => ({ ...mockDocuments[0], doc_id: String(i), file_name: file.name }))
      return Response.json(documents, { status: 201 })
    }
    if (url === '/api/documents') return Response.json(documents)
    throw new Error('Неожиданный запрос ' + url)
  }))
  showPage()
  fireEvent.drop(await screen.findByLabelText('Выберите файлы набора'), { dataTransfer: { files } })
  expect(await screen.findByRole('button', { name: 'Запустить анализ (5)' })).toBeTruthy()
  files.forEach((file, i) => expect(upload.mock.calls[0][0][i]).toBe(file))
})

it('принимает смешанный комплект поддерживаемых форматов через выбор файлов', async () => {
  const names = ['нормы.TXT', 'регламент.MD', 'осмотр.DOCX', 'инструкция.pdf', 'измерения.xlsx']
  const files = names.map(name => new File(['Данные'], name))
  const upload = vi.fn()
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (url === '/api/health') return Response.json({ llm_mode: 'off' })
    if (url === '/api/documents' && init?.method === 'POST') {
      upload((init.body as FormData).getAll('files').map(f => (f as File).name))
      return Response.json([], { status: 201 })
    }
    return Response.json([])
  }))
  showPage()
  const input = await screen.findByLabelText('Выберите файлы набора')
  expect(input.getAttribute('accept')).toBe('.txt,.md,.docx,.pdf,.xlsx')
  fireEvent.change(input, { target: { files } })
  await waitFor(() => expect(upload).toHaveBeenCalledWith(names))
})

it('кнопка «Попробовать на примере» загружает пример и ведёт к результатам', async () => {
  const pair = ['demo1_normativ.txt', 'demo2_reglament.txt'].map((name, i) => ({ ...mockDocuments[0], doc_id: `DOC-20${i}`, file_name: name }))
  let documents: typeof mockDocuments = []
  let analysis: unknown
  let resolveHealth!: (response: Response) => void
  const pendingHealth = new Promise<Response>(resolve => { resolveHealth = resolve })
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (url === '/api/health') return pendingHealth
    if (url === '/api/documents' && init?.method === 'POST') {
      documents = pair
      return Response.json(pair, { status: 201 })
    }
    if (url === '/api/documents') return Response.json(documents)
    if (url === '/api/analyses' && init?.method === 'POST') {
      analysis = JSON.parse(String(init.body))
      return Response.json({ run_id: 'RUN-0040', status: 'queued' }, { status: 202 })
    }
    if (url === '/api/analyses/RUN-0040') return Response.json({ run_id: 'RUN-0040', status: 'done' })
    throw new Error(`Неожиданный запрос ${url}`)
  }))
  showPage()
  fireEvent.click(await screen.findByRole('button', { name: 'Попробовать на примере' }))
  resolveHealth(Response.json({ llm_mode: 'online' }))
  expect(await screen.findByRole('heading', { name: '/findings?run=RUN-0040' })).toBeTruthy()
  expect(analysis).toEqual({ llm_mode: 'online', doc_ids: ['DOC-200', 'DOC-201'] })
})

it('«Выбрать все» в шапке таблицы снимает и ставит все документы в анализ', async () => {
  const documents = ['a', 'b', 'c'].map((name, i) => ({
    ...mockDocuments[0], doc_id: `DOC-00${i + 1}`, file_name: `${name}.txt`,
  }))
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url === '/api/health') return Response.json({ llm_mode: 'off' })
    if (url === '/api/documents') return Response.json(documents)
    throw new Error(`Неожиданный запрос ${url}`)
  }))
  showPage()
  await screen.findByText('a.txt')
  const all = screen.getByRole('checkbox', { name: 'Выбрать все документы' }) as HTMLInputElement
  expect(all.checked).toBe(true)

  fireEvent.click(all)
  expect(all.checked).toBe(false)
  expect((screen.getByRole('button', { name: 'Запустить анализ (0)' }) as HTMLButtonElement).disabled).toBe(true)

  fireEvent.click(screen.getByRole('checkbox', { name: 'Включить в анализ b.txt' }))
  expect(all.checked).toBe(false)
  expect(all.indeterminate).toBe(true)

  fireEvent.click(all)
  expect(all.checked).toBe(true)
  expect(all.indeterminate).toBe(false)
  expect(screen.getByRole('button', { name: 'Запустить анализ (3)' })).toBeTruthy()
})

it('оператор указывает тип нераспознанного документа, и уровень подставляется по иерархии', async () => {
  const unknown = {
    ...mockDocuments[0], doc_id: 'DOC-007', file_name: 'АП-25.pdf', format: 'pdf',
    doc_type: null, priority_level: null, designation: null, metadata_edited: false,
  } as unknown as typeof mockDocuments[number]
  let documents = [unknown]
  let patch: unknown
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (url === '/api/health') return Response.json({ llm_mode: 'off' })
    if (url === '/api/documents') return Response.json(documents)
    if (url === '/api/documents/DOC-007/text') return Response.json({ doc_id: 'DOC-007', source_text: 'АВИАЦИОННЫЕ ПРАВИЛА', clauses: [] })
    if (url === '/api/documents/DOC-007' && init?.method === 'PATCH') {
      patch = JSON.parse(String(init.body))
      documents = [{ ...unknown, doc_type: 'normative', priority_level: 1, designation: 'АП-25', metadata_edited: true }]
      return Response.json(documents[0])
    }
    throw new Error(`Неожиданный запрос ${url}`)
  }))
  showPage()
  fireEvent.click(await screen.findByRole('button', { name: 'Открыть текст АП-25.pdf' }))
  const form = await screen.findByRole('form', { name: 'Сведения для иерархии' })
  const level = within(form).getByLabelText('Уровень') as HTMLInputElement
  expect(level.value).toBe('')

  fireEvent.change(within(form).getByLabelText('Тип'), { target: { value: 'normative' } })
  expect(level.value).toBe('1')
  fireEvent.change(within(form).getByLabelText('Обозначение'), { target: { value: ' АП-25 ' } })
  fireEvent.click(within(form).getByRole('button', { name: 'Сохранить' }))

  expect(await within(form).findByText('Сохранено. Запустите анализ заново.')).toBeTruthy()
  expect(patch).toEqual({ doc_type: 'normative', priority_level: 1, designation: 'АП-25' })
  const row = screen.getByRole('button', { name: 'Открыть текст АП-25.pdf' }).closest('tr')!
  await waitFor(() => expect(within(row).getByText('Норматив')).toBeTruthy())
  expect(row.querySelector('[data-label="Уровень"]')!.textContent).toBe('1')
})
