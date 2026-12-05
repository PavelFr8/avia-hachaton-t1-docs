import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import type { HelpTopic } from '../api/types'
import { HelpPage } from './HelpPage'

const topics: HelpTopic[] = [
  { topic_id: 'formats', question: 'Какие форматы документов поддерживаются?', answer: 'TXT, DOCX, PDF и XLSX.' },
  { topic_id: 'export_report', question: 'Как скачать отчёт?', answer: 'JSON, HTML и DOCX.' },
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

it('выводит вопросы и ответы справки', async () => {
  showPage()
  expect(await screen.findByText('Как скачать отчёт?', { selector: 'summary' })).toBeTruthy()
  expect(screen.getAllByText(/Какие форматы/, { selector: 'summary' })).toHaveLength(1)
  expect(screen.getByText('JSON, HTML и DOCX.')).toBeTruthy()
})

it('на странице нет чата: вопрос задаётся помощнику', async () => {
  const onAskAssistant = showPage()
  await screen.findByText('Как скачать отчёт?', { selector: 'summary' })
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
