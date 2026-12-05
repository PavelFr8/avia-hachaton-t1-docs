import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { App } from './App'
import { api } from './api/client'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function open(path: string) {
  vi.spyOn(api, 'listAnalyses').mockResolvedValue([])
  vi.spyOn(api, 'listDocuments').mockResolvedValue([])
  render(<QueryClientProvider client={new QueryClient()}>
    <MemoryRouter initialEntries={[path]}><App /></MemoryRouter>
  </QueryClientProvider>)
}

it('opens the studio home and links to real uploads even before the first run', async () => {
  open('/')
  expect(await screen.findByRole('heading', { name: /Проверка документов/i })).toBeTruthy()
  expect(within(screen.getByRole('main')).getByRole('link', { name: '＋ Новая проверка' }).getAttribute('href')).toBe('/documents')
  expect(screen.getByRole('heading', { name: 'Последние проверки' })).toBeTruthy()
  expect(screen.queryByText('Claude')).toBeNull()
  expect(screen.queryByText('Codex')).toBeNull()
})

it('shows an honest empty history for a new workspace', async () => {
  open('/history')
  expect(await screen.findByText('Проверок пока нет')).toBeTruthy()
})

it('кнопка помощника есть на каждой странице, «Спросить помощника» в «Помощи» открывает чат', async () => {
  vi.spyOn(api, 'listHelpTopics').mockResolvedValue([])
  open('/help')
  expect(screen.getByRole('button', { name: 'Открыть помощника' })).toBeTruthy()
  fireEvent.click(await screen.findByRole('button', { name: 'Спросить помощника' }))
  expect(screen.getByRole('dialog', { name: 'Помощник' })).toBeTruthy()
})

it('на главной нет подвала, кнопка помощника на месте', async () => {
  open('/')
  await screen.findByRole('heading', { name: /Проверка документов/i })
  expect(screen.queryByRole('contentinfo')).toBeNull()
  expect(screen.queryByText(/Команда CLODEX/)).toBeNull()
  expect(screen.getByRole('button', { name: 'Открыть помощника' })).toBeTruthy()
})
