import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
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
  expect(screen.getByRole('link', { name: 'Новая проверка' }).getAttribute('href')).toBe('/documents')
})

it('shows an honest empty history for a new workspace', async () => {
  open('/history')
  expect(await screen.findByText('Проверок пока нет')).toBeTruthy()
})
