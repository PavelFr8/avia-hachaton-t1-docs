import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import type { HelpTopic } from '../api/types'
import { HelpPage } from './HelpPage'

const topics: HelpTopic[] = [
  { topic_id: 'formats', question: 'Какие форматы документов поддерживаются?', answer: 'TXT, DOCX, PDF и XLSX.' },
  { topic_id: 'demo_set', question: 'Как попробовать на примере?', answer: 'Нажмите «Попробовать на примере».' },
  { topic_id: 'verdicts', question: 'Что означают вердикты?', answer: 'Противоречие, редакция и другие.' },
  { topic_id: 'export_report', question: 'Как скачать отчёт?', answer: 'JSON, HTML и DOCX.' },
  { topic_id: 'help_privacy', question: 'Можно ли вставлять в чат текст документов?', answer: 'Нет.' },
]

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function showPage() {
  vi.spyOn(api, 'listHelpTopics').mockResolvedValue(topics)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter><HelpPage /></MemoryRouter></QueryClientProvider>)
}

const field = () => screen.getByLabelText('Ваш вопрос') as HTMLTextAreaElement | HTMLInputElement

it('выводит темы из справки и предупреждение', async () => {
  showPage()
  expect(await screen.findByText('Как скачать отчёт?', { selector: 'summary' })).toBeTruthy()
  expect(screen.getAllByText(/Какие форматы/, { selector: 'summary' })).toHaveLength(1)
  expect(screen.getByText('Не вставляйте в чат текст документов')).toBeTruthy()
})

it('вопрос показывает реплику пользователя и ответ с меткой «из справки»', async () => {
  const ask = vi.spyOn(api, 'askHelp').mockResolvedValue({ answer: 'Ответ из FAQ', source: 'faq', topic_ids: ['formats'] })
  showPage()
  await screen.findByText('Как скачать отчёт?', { selector: 'summary' })
  fireEvent.change(field(), { target: { value: 'Какие файлы можно?' } })
  fireEvent.click(screen.getByRole('button', { name: 'Отправить' }))
  expect(await screen.findByText('Ответ из FAQ')).toBeTruthy()
  expect(screen.getByText('Какие файлы можно?', { selector: '.help-msg p' })).toBeTruthy()
  expect(screen.getByText('из справки')).toBeTruthy()
  expect(ask).toHaveBeenCalledWith({ question: 'Какие файлы можно?', history: [] })
  expect(field().value).toBe('')
})

it('ответ модели помечается «ответ модели», история уходит в следующий запрос', async () => {
  const ask = vi.spyOn(api, 'askHelp').mockResolvedValue({ answer: 'Ответ LLM', source: 'llm', topic_ids: [] })
  showPage()
  fireEvent.change(field(), { target: { value: 'Первый' } })
  fireEvent.click(screen.getByRole('button', { name: 'Отправить' }))
  expect(await screen.findByText('ответ модели')).toBeTruthy()
  fireEvent.change(field(), { target: { value: 'Второй' } })
  fireEvent.click(screen.getByRole('button', { name: 'Отправить' }))
  await waitFor(() => expect(ask).toHaveBeenCalledTimes(2))
  expect(ask.mock.calls[1][0].history).toEqual([
    { role: 'user', text: 'Первый' },
    { role: 'assistant', text: 'Ответ LLM' },
  ])
})

it('в history уходят не больше 6 последних реплик', async () => {
  const ask = vi.spyOn(api, 'askHelp').mockResolvedValue({ answer: 'A', source: 'llm', topic_ids: [] })
  showPage()
  for (let i = 1; i <= 5; i++) {
    fireEvent.change(field(), { target: { value: `Q${i}` } })
    fireEvent.click(screen.getByRole('button', { name: 'Отправить' }))
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(i))
    await waitFor(() => expect(screen.getAllByText('A', { selector: '.help-msg p' })).toHaveLength(i))
  }
  expect(ask.mock.calls[4][0].history).toHaveLength(6)
  expect(ask.mock.calls[4][0].history?.[5]).toEqual({ role: 'assistant', text: 'A' })
})

it('клик по подсказке отправляет её текст', async () => {
  const ask = vi.spyOn(api, 'askHelp').mockResolvedValue({ answer: 'Готово', source: 'faq', topic_ids: ['demo_set'] })
  showPage()
  fireEvent.click(await screen.findByRole('button', { name: 'Как попробовать на примере?' }))
  await waitFor(() => expect(ask).toHaveBeenCalledWith({ question: 'Как попробовать на примере?', history: [] }))
  expect(await screen.findByText('Готово')).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Можно ли вставлять в чат текст документов?' })).toBeNull()
})

it('ошибка askHelp показывает alert и оставляет текст в поле', async () => {
  vi.spyOn(api, 'askHelp').mockRejectedValue(new Error('500'))
  showPage()
  fireEvent.change(field(), { target: { value: 'Мой вопрос' } })
  fireEvent.click(screen.getByRole('button', { name: 'Отправить' }))
  expect(await screen.findByRole('alert')).toBeTruthy()
  expect(field().value).toBe('Мой вопрос')
})

it('кнопка заблокирована при пустом или пробельном вводе', () => {
  showPage()
  const button = screen.getByRole('button', { name: 'Отправить' }) as HTMLButtonElement
  expect(button.disabled).toBe(true)
  fireEvent.change(field(), { target: { value: '   ' } })
  expect(button.disabled).toBe(true)
  expect(field().getAttribute('maxlength')).toBe('500')
})

it('после ответа лог прокручивается к последней реплике', async () => {
  vi.spyOn(api, 'askHelp').mockResolvedValue({ answer: 'Свежий ответ', source: 'faq', topic_ids: [] })
  showPage()
  const log = screen.getByRole('log')
  Object.defineProperty(log, 'scrollHeight', { configurable: true, value: 524 })
  expect(log.scrollTop).toBe(0)
  fireEvent.change(field(), { target: { value: 'Вопрос' } })
  fireEvent.click(screen.getByRole('button', { name: 'Отправить' }))
  await screen.findByText('Свежий ответ')
  await waitFor(() => expect(log.scrollTop).toBe(524))
})
