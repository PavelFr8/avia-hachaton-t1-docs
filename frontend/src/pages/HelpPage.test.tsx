import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import type { HelpTopic } from '../api/types'
import { HelpPage } from './HelpPage'

const topics: HelpTopic[] = [
  { topic_id: 'formats', question: 'Какие форматы документов поддерживаются?', answer: 'TXT, DOCX, PDF и XLSX.' },
  { topic_id: 'run_analysis', question: 'Как запустить анализ?', answer: 'Выберите документы и нажмите «Запустить анализ».' },
  { topic_id: 'export_report', question: 'Как скачать отчёт?', answer: 'JSON, HTML и DOCX.' },
  { topic_id: 'new_topic', question: 'Новый вопрос справки', answer: 'Ответ на новый вопрос.' },
]

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function showPage(onAskAssistant = vi.fn()) {
  vi.spyOn(api, 'listHelpTopics').mockResolvedValue(topics)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter><HelpPage onAskAssistant={onAskAssistant} /></MemoryRouter></QueryClientProvider>)
  return onAskAssistant
}

it('группирует вопросы, сворачивает группы при загрузке и показывает новые темы', async () => {
  showPage()
  const start = (await screen.findByText('Загрузка и запуск')).closest('details')!
  const reports = screen.getByText('Отчёты и журнал').closest('details')!
  const other = screen.getByText('Другие вопросы').closest('details')!
  expect(start.open).toBe(false)
  expect(reports.open).toBe(false)
  expect(other.open).toBe(false)
  expect(within(start).getByText('Как запустить анализ?').closest('summary')).toBeTruthy()
  expect(within(start).getByText(/Какие форматы/).closest('summary')).toBeTruthy()
  expect(within(other).getByText('Новый вопрос справки')).toBeTruthy()
  const exportQuestion = within(reports).getByText('Как скачать отчёт?')
  expect(exportQuestion.closest('details')?.open).toBe(false)
  expect(within(reports).getByText('JSON, HTML и DOCX.')).toBeTruthy()
})

it('на странице нет чата: вопрос задаётся помощнику', async () => {
  const onAskAssistant = showPage()
  await screen.findByText('Отчёты и журнал')
  expect(screen.queryByLabelText('Ваш вопрос')).toBeNull()
  expect(screen.queryByRole('log')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Спросить помощника' }))
  expect(onAskAssistant).toHaveBeenCalledTimes(1)
})

it('ошибка загрузки тем показывает alert', async () => {
  vi.spyOn(api, 'listHelpTopics').mockRejectedValue(new Error('500'))
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter><HelpPage onAskAssistant={vi.fn()} /></MemoryRouter></QueryClientProvider>)
  expect(await screen.findByRole('alert')).toBeTruthy()
})
