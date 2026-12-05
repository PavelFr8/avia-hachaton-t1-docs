import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import { mockDocuments, mockFindings, mockRun } from '../api/mocks'
import { FindingsPage } from './FindingsPage'

const group = {
  group_id: 'GR-01', subject: 'Толщина покрытия', reason: 'ФАП устанавливает минимум 7 мм.',
  actionable: true, accepted: false, finding_ids: ['FND-0001', 'FND-0002'],
  members: [3, 1, 2].map(level => ({
    doc_id: mockDocuments[level - 1].doc_id, file_name: 'версия-' + level + '.txt', claim_id: 'CLM-' + level,
    priority_level: level, value: level === 2 ? '9 мм' : '7 мм',
    span: { ...mockFindings[0].claim_a.span, clause_label: 'п. ' + level },
    finding_id: level === 2 ? 'FND-0001' : null,
    status: level === 1 ? 'source' : level === 2 ? 'change' : 'agrees',
    replace_from: level === 2 ? '9 мм' : null, replace_to: level === 2 ? '7 мм' : null,
  })),
}

function showPage(url = '/findings?run=RUN-0001&view=groups') {
  const done = { ...mockRun, status: 'done' as const }
  vi.spyOn(api, 'listAnalyses').mockResolvedValue([done])
  vi.spyOn(api, 'listDocuments').mockResolvedValue(mockDocuments)
  vi.spyOn(api, 'getAnalysis').mockResolvedValue(done)
  vi.spyOn(api, 'listFindings').mockResolvedValue(mockFindings)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[url]}><FindingsPage /></MemoryRouter></QueryClientProvider>)
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

it('показывает группу по уровням и принимает предложенные замены одним запросом', async () => {
  let accepted = false
  const fetchGroup = vi.fn(async (path: string, init?: RequestInit) => {
    if (path === '/api/analyses/RUN-0001/groups/GR-01/accept' && init?.method === 'POST') {
      accepted = true
      return Response.json({ ...group, accepted }, { status: 201 })
    }
    return Response.json([{ ...group, accepted }])
  })
  vi.stubGlobal('fetch', fetchGroup)
  showPage('/findings?run=RUN-0001')
  fireEvent.click(await screen.findByRole('link', { name: 'По требованиям' }))
  const card = within(await screen.findByRole('region', { name: group.subject }))
  const rows = card.getAllByRole('listitem')
  expect(rows.slice(0, 3).map(row => row.querySelector('strong')?.textContent))
    .toEqual(['версия-1.txt', 'версия-2.txt', 'версия-3.txt'])
  expect(rows[1].querySelector('del')?.textContent).toBe('9 мм')
  expect(rows[1].querySelector('ins')?.textContent).toBe('7 мм')
  expect(card.getByText(group.reason)).toBeTruthy()
  fireEvent.click(card.getByText('Пары документов (2)'))
  const ids = card.getAllByRole('link').map(a => new URL(a.getAttribute('href')!, 'http://localhost').searchParams.get('finding'))
  expect(ids).toEqual(group.finding_ids)
  fireEvent.click(card.getByRole('button', { name: 'Принять 1 замену' }))
  expect(await card.findByText('Замены приняты')).toBeTruthy()
  expect(card.getByText('Замена принята')).toBeTruthy()
  expect(fetchGroup.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(1)
  expect(card.queryByRole('button', { name: /Принять/ })).toBeNull()
})

it('сохраняет доступ к парам на стенде без групп', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({ detail: 'Not Found' }, { status: 404 })))
  showPage()
  expect(await screen.findByText('Группы требований недоступны для этой проверки.')).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Открыть пары' }).getAttribute('href')).toBe('/findings?run=RUN-0001&view=all')
})

it('при отказе сервера обновляет группу и показывает причину без отметки о принятии', async () => {
  let conflict = false
  vi.stubGlobal('fetch', vi.fn(async (_: string, init?: RequestInit) => {
    if (init?.method === 'POST') {
      conflict = true
      return Response.json({ detail: 'Есть другое решение эксперта' }, { status: 409 })
    }
    return Response.json([{ ...group, actionable: !conflict }])
  }))
  showPage()
  fireEvent.click(await screen.findByRole('button', { name: 'Принять 1 замену' }))
  expect((await screen.findByRole('alert')).textContent).toContain('Есть другое решение эксперта')
  expect(screen.queryByText('Замены приняты')).toBeNull()
  expect(screen.queryByRole('button', { name: /Принять/ })).toBeNull()
})
