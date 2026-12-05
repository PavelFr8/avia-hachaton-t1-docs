import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import type { HelpTopic } from '../api/types'
import { HelpChat } from './HelpChat'

const topics: HelpTopic[] = [
  { topic_id: 'formats', question: 'Какие форматы документов поддерживаются?', answer: 'TXT, DOCX, PDF и XLSX.' },
  { topic_id: 'demo_set', question: 'Как попробовать на примере?', answer: 'Нажмите «Попробовать на примере».' },
  { topic_id: 'verdicts', question: 'Что означают вердикты?', answer: 'Противоречие, редакция и другие.' },
  { topic_id: 'export_report', question: 'Как скачать отчёт?', answer: 'JSON, HTML и DOCX.' },
]

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function Harness() {
  const [open, setOpen] = useState(false)
  return <HelpChat open={open} onOpenChange={setOpen} />
}

function showChat() {
  vi.spyOn(api, 'listHelpTopics').mockResolvedValue(topics)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><Harness /></QueryClientProvider>)
  fireEvent.click(screen.getByRole('button', { name: 'Открыть помощника' }))
}

const field = () => screen.getByLabelText('Ваш вопрос') as HTMLInputElement

function send(text: string) {
  fireEvent.change(field(), { target: { value: text } })
  fireEvent.click(screen.getByRole('button', { name: 'Отправить' }))
}

it('круглая кнопка открывает чат и ставит курсор в поле вопроса', () => {
  vi.spyOn(api, 'listHelpTopics').mockResolvedValue(topics)
  render(<QueryClientProvider client={new QueryClient()}><Harness /></QueryClientProvider>)
  const toggle = screen.getByRole('button', { name: 'Открыть помощника' })
  expect(toggle.getAttribute('aria-expanded')).toBe('false')
  expect(screen.queryByRole('dialog')).toBeNull()
  fireEvent.click(toggle)
  expect(screen.getByRole('dialog', { name: 'Помощник' })).toBeTruthy()
  expect(document.activeElement).toBe(field())
  expect(screen.getByRole('button', { name: 'Закрыть помощника' }).getAttribute('aria-expanded')).toBe('true')
  expect(screen.getByText('Не вставляйте в чат текст документов')).toBeTruthy()
})

it('Escape закрывает чат и возвращает фокус на кнопку', () => {
  showChat()
  fireEvent.keyDown(field(), { key: 'Escape' })
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Открыть помощника' }))
})

it('переписка сохраняется после закрытия и повторного открытия', async () => {
  vi.spyOn(api, 'askHelp').mockResolvedValue({ answer: 'Ответ из FAQ', source: 'faq', topic_ids: ['formats'] })
  showChat()
  send('Какие файлы можно?')
  expect(await screen.findByText('Ответ из FAQ')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Закрыть помощника' }))
  fireEvent.click(screen.getByRole('button', { name: 'Открыть помощника' }))
  expect(screen.getByText('Ответ из FAQ')).toBeTruthy()
})

it('вопрос показывает реплику пользователя и ответ с меткой «из справки»', async () => {
  const ask = vi.spyOn(api, 'askHelp').mockResolvedValue({ answer: 'Ответ из FAQ', source: 'faq', topic_ids: ['formats'] })
  showChat()
  send('Какие файлы можно?')
  expect(await screen.findByText('Ответ из FAQ')).toBeTruthy()
  expect(screen.getByText('Какие файлы можно?', { selector: '.hc-msg p' })).toBeTruthy()
  expect(screen.getByText('из справки')).toBeTruthy()
  expect(ask).toHaveBeenCalledWith({ question: 'Какие файлы можно?', history: [] })
  expect(field().value).toBe('')
})

it('ответ модели помечается «ответ модели», история уходит в следующий запрос', async () => {
  const ask = vi.spyOn(api, 'askHelp').mockResolvedValue({ answer: 'Ответ LLM', source: 'llm', topic_ids: [] })
  showChat()
  send('Первый')
  expect(await screen.findByText('ответ модели')).toBeTruthy()
  send('Второй')
  await waitFor(() => expect(ask).toHaveBeenCalledTimes(2))
  expect(ask.mock.calls[1][0].history).toEqual([
    { role: 'user', text: 'Первый' },
    { role: 'assistant', text: 'Ответ LLM' },
  ])
})

it('в history уходят не больше 6 последних реплик', async () => {
  const ask = vi.spyOn(api, 'askHelp').mockResolvedValue({ answer: 'A', source: 'llm', topic_ids: [] })
  showChat()
  for (let i = 1; i <= 5; i++) {
    send(`Q${i}`)
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(i))
    await waitFor(() => expect(screen.getAllByText('A', { selector: '.hc-msg p' })).toHaveLength(i))
  }
  expect(ask.mock.calls[4][0].history).toHaveLength(6)
  expect(ask.mock.calls[4][0].history?.[5]).toEqual({ role: 'assistant', text: 'A' })
})

it('до первого вопроса показывает три подсказки, клик отправляет текст подсказки', async () => {
  const ask = vi.spyOn(api, 'askHelp').mockResolvedValue({ answer: 'Готово', source: 'faq', topic_ids: ['demo_set'] })
  showChat()
  fireEvent.click(await screen.findByRole('button', { name: 'Как попробовать на примере?' }))
  await waitFor(() => expect(ask).toHaveBeenCalledWith({ question: 'Как попробовать на примере?', history: [] }))
  expect(await screen.findByText('Готово')).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Как скачать отчёт?' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Какие форматы документов поддерживаются?' })).toBeNull()
})

it('ошибка askHelp показывает alert и оставляет текст в поле', async () => {
  vi.spyOn(api, 'askHelp').mockRejectedValue(new Error('500'))
  showChat()
  send('Мой вопрос')
  expect(await screen.findByRole('alert')).toBeTruthy()
  expect(field().value).toBe('Мой вопрос')
})

it('кнопка «Отправить» заблокирована при пустом или пробельном вводе', () => {
  showChat()
  const button = screen.getByRole('button', { name: 'Отправить' }) as HTMLButtonElement
  expect(button.disabled).toBe(true)
  fireEvent.change(field(), { target: { value: '   ' } })
  expect(button.disabled).toBe(true)
  expect(field().getAttribute('maxlength')).toBe('500')
})

it('после ответа лог прокручивается к последней реплике', async () => {
  vi.spyOn(api, 'askHelp').mockResolvedValue({ answer: 'Свежий ответ', source: 'faq', topic_ids: [] })
  showChat()
  const log = screen.getByRole('log')
  Object.defineProperty(log, 'scrollHeight', { configurable: true, value: 524 })
  send('Вопрос')
  await screen.findByText('Свежий ответ')
  await waitFor(() => expect(log.scrollTop).toBe(524))
})
