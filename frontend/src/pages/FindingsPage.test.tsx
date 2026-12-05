import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import { mockDocuments, mockFindings, mockRun } from '../api/mocks'
import type { Decision, Finding } from '../api/types'
import { FindingsPage } from './FindingsPage'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function showPage(url = '/') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[url]}><FindingsPage /></MemoryRouter></QueryClientProvider>)
}

function mockFinishedRun(findings: Finding[] = mockFindings) {
  const done = { ...mockRun, status: 'done' as const }
  vi.spyOn(api, 'listAnalyses').mockResolvedValue([done])
  vi.spyOn(api, 'listDocuments').mockResolvedValue(mockDocuments)
  vi.spyOn(api, 'getAnalysis').mockResolvedValue(done)
  vi.spyOn(api, 'listFindings').mockResolvedValue(findings)
}

async function tileValue(label: string) {
  const term = await screen.findByText(label, { selector: 'dt' })
  return term.nextElementSibling?.textContent
}

it('сводка показывает итоги проверки по моковым находкам', async () => {
  mockFinishedRun()
  showPage()
  expect(await tileValue('Всего находок')).toBe('15')
  expect(await tileValue('Требуют решения')).toBe('14')
  expect(await tileValue('Противоречия')).toBe('8')
  expect(await tileValue('Не противоречие')).toBe('3')
  expect(screen.getByText('из них высокой критичности: 6')).toBeTruthy()
  expect(screen.getByText('Решено 1 из 15')).toBeTruthy()
  expect(screen.getAllByRole('article')).toHaveLength(6)
  expect(screen.getByRole('img', { name: /^Находки по типам: Числовое значение — 5, открыто 4/ })).toBeTruthy()
  expect(screen.getByRole('img', { name: /^Вердикты: Противоречие — 8/ })).toBeTruthy()
  expect(screen.getByRole('img', { name: /^Критичность: Высокая — 6/ })).toBeTruthy()
  expect(screen.getByRole('table', { name: 'Находки по парам документов' })).toBeTruthy()
  expect(screen.queryByRole('searchbox', { name: 'Найти находку' })).toBeNull()
})

it('карточка типа ведёт к списку этого типа и к разбору его первой открытой находки', async () => {
  mockFinishedRun()
  showPage()
  const units = await screen.findByRole('article', { name: 'Единицы измерения' })
  expect(within(units).getByRole('link', { name: /Разобрать/ }).getAttribute('href')).toBe('/findings?run=RUN-0001&type=units&finding=FND-0002')
  const numeric = screen.getByRole('article', { name: 'Числовое значение' })
  expect(within(numeric).getByRole('link', { name: /Разобрать/ }).getAttribute('href')).toBe('/findings?run=RUN-0001&type=numeric&finding=FND-0009')
  const list = within(units).getByRole('link', { name: 'Список' })
  expect(list.getAttribute('href')).toBe('/findings?run=RUN-0001&type=units')
  fireEvent.click(list)
  expect((await screen.findByRole('link', { name: /К сводке/ })).getAttribute('href')).toBe('/findings?run=RUN-0001')
  expect(await screen.findAllByRole('row')).toHaveLength(1 + 2)
})

it('кнопка «Разобрать все» ведёт к первой открытой находке', async () => {
  mockFinishedRun()
  showPage()
  const reviewAll = await screen.findByRole('link', { name: /Разобрать все/ })
  expect(reviewAll.textContent).toContain('14 открытых')
  expect(reviewAll.getAttribute('href')).toBe('/findings?run=RUN-0001&finding=FND-0002')
  fireEvent.click(reviewAll)
  expect(await screen.findByText('Находка 2 из 15')).toBeTruthy()
})

it('view=all показывает весь список и ссылку на сводку', async () => {
  mockFinishedRun()
  showPage('/findings?run=RUN-0001&view=all')
  expect((await screen.findByRole('link', { name: /К сводке/ })).getAttribute('href')).toBe('/findings?run=RUN-0001')
  expect(await screen.findAllByRole('row')).toHaveLength(1 + 15)
  expect(screen.queryByText('Всего находок', { selector: 'dt' })).toBeNull()
})

it('сброс фильтра по типу в списке оставляет список, а не уводит на сводку', async () => {
  mockFinishedRun()
  showPage('/findings?run=RUN-0001&type=units')
  expect(await screen.findAllByRole('row')).toHaveLength(1 + 2)
  fireEvent.change(screen.getByRole('combobox', { name: 'Тип' }), { target: { value: '' } })
  expect(await screen.findAllByRole('row')).toHaveLength(1 + 15)
})

it('проверка без находок: «Расхождений не найдено», ссылка к документам и никаких графиков', async () => {
  mockFinishedRun([])
  showPage()
  expect(await screen.findByRole('heading', { name: 'Расхождений не найдено' })).toBeTruthy()
  expect(screen.getByRole('link', { name: 'К документам' }).getAttribute('href')).toBe('/documents')
  expect(screen.queryByRole('img')).toBeNull()
  expect(screen.queryByRole('link', { name: /Разобрать/ })).toBeNull()
})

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

it('студия на type=units ходит только по находкам этого типа и сохраняет фильтр в ссылках', async () => {
  mockFinishedRun()
  showPage('/findings?run=RUN-0001&type=units&finding=FND-0002')
  expect(await screen.findByText('Находка 1 из 2')).toBeTruthy()
  expect(within(screen.getByRole('navigation', { name: 'Переход к находке' })).getAllByRole('link')).toHaveLength(2)
  const nextLink = screen.getByRole('link', { name: /Следующее/ })
  expect(nextLink.getAttribute('href')).toContain('type=units')
  fireEvent.click(nextLink)
  expect(await screen.findByText('Находка 2 из 2')).toBeTruthy()
})

it('type без находок: «По выбранным условиям находок нет» и ссылка «К сводке»', async () => {
  mockFinishedRun(mockFindings.filter(f => f.type !== 'terminology'))
  showPage('/findings?run=RUN-0001&type=terminology')
  expect(await screen.findByText('По выбранным условиям находок нет.')).toBeTruthy()
  expect(screen.getAllByRole('link', { name: /К сводке/ })).toHaveLength(1)
})

it('список: вкладки статуса считают в рамках типа, бейдж «Требует решения» на месте, «Разобрать» идёт в рамках типа', async () => {
  mockFinishedRun()
  showPage('/findings?run=RUN-0001&type=units')
  expect((await screen.findByRole('button', { name: /^Все/ })).textContent).toContain('2')
  expect(screen.getByRole('button', { name: /^Открытые/ }).textContent).toContain('2')
  expect(screen.getByRole('button', { name: /^Решённые/ }).textContent).toContain('0')
  expect(screen.getAllByText(/Требует решения/)).toHaveLength(2)
  expect(screen.getAllByRole('link', { name: /Разобрать\s*›/ })[0].getAttribute('href')).toBe('/findings?run=RUN-0001&type=units&finding=FND-0002')
})

it('в колонке «Решение» списка назван выбранный вариант: источник, новый вариант или отказ', async () => {
  const decide = (finding: Finding, action: Decision['action'], final_text?: string): Finding => ({ ...finding, decision: {
    decision_id: finding.finding_id.replace('FND-', 'DEC-'), run_id: 'RUN-0001', finding_id: finding.finding_id,
    action, user: 'expert', original_text: null, at: '2026-12-06T10:00:00+03:00', ...(final_text ? { final_text } : {}),
  } })
  const [ruleChoice, otherSource, custom, rejected, open] = mockFindings
  const pickSecond = `Принять формулировку из doc4.txt, ${otherSource.claim_b.span.clause_label}: «${otherSource.claim_b.span.quote}».`
  mockFinishedRun([
    decide(ruleChoice, 'accept'),
    decide(otherSource, 'edit', pickSecond),
    decide(custom, 'edit', 'Сверить акт с заводом-изготовителем.'),
    decide(rejected, 'reject'),
    { ...open, decision: null },
  ])
  showPage('/?run=RUN-0001&view=all')
  const table = await screen.findByRole('table', { name: 'Результаты проверки документов' })
  const statuses = within(table).getAllByRole('row').slice(1).map(row => row.querySelector('.rv-badge')?.textContent?.trim())
  expect(statuses).toEqual(['✓ Первый источник', '✓ Второй источник', '✎ Новый вариант', '✕ Отклонено', '⚠ Требует решения'])
  expect(within(table).queryByText('Изменено')).toBeNull()
})

const undecided = () => mockFindings.map(finding => ({ ...finding, decision: null }))

it('после сводки спрашивает: выгрузить отчёт или внести изменения', async () => {
  mockFinishedRun()
  showPage()
  const next = await screen.findByRole('region', { name: 'Что дальше?' })
  expect(within(next).getByRole('link', { name: /Внести изменения/ }).getAttribute('href')).toBe('/findings?run=RUN-0001&finding=FND-0002')
  expect(within(next).getByRole('button', { name: 'Выгрузить отчёт' })).toBeTruthy()
  expect(screen.getByText(/Материал для проверки экспертом/)).toBeTruthy()
  expect(screen.queryByRole('link', { name: 'JSON' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Собрать черновик редакции' })).toBeNull()
})

it('окно выгрузки: отчёт одного формата, копии и diff галочками', async () => {
  mockFinishedRun()
  showPage()
  fireEvent.click(within(await screen.findByRole('region', { name: 'Что дальше?' })).getByRole('button', { name: 'Выгрузить отчёт' }))
  const dialog = screen.getByRole('dialog', { name: 'Выгрузка отчёта' })
  const download = () => within(dialog).getByRole('link', { name: 'Скачать архив' }).getAttribute('href')
  expect((within(dialog).getByRole('radio', { name: /HTML/ }) as HTMLInputElement).checked).toBe(true)
  expect(download()).toBe('/api/exports/RUN-0001?report=html&include=drafts&include=diffs')
  fireEvent.click(within(dialog).getByRole('radio', { name: /JSON/ }))
  fireEvent.click(within(dialog).getByRole('checkbox', { name: /Изменения/ }))
  expect(download()).toBe('/api/exports/RUN-0001?report=json&include=drafts')
  expect(within(dialog).getAllByRole('radio').filter(radio => (radio as HTMLInputElement).checked)).toHaveLength(1)
  fireEvent.click(within(dialog).getByRole('button', { name: 'Отмена' }))
  expect(screen.queryByRole('dialog')).toBeNull()
})

it('пока решений нет, в архив идёт только отчёт', async () => {
  mockFinishedRun(undecided())
  showPage('/findings?run=RUN-0001&view=all')
  fireEvent.click(await screen.findByRole('button', { name: 'Выгрузить' }))
  const dialog = screen.getByRole('dialog', { name: 'Выгрузка отчёта' })
  for (const name of [/Согласованные копии/, /Изменения/]) {
    const box = within(dialog).getByRole('checkbox', { name }) as HTMLInputElement
    expect(box.disabled).toBe(true)
    expect(box.checked).toBe(false)
  }
  expect(within(dialog).getByText('Появятся после решений по находкам.')).toBeTruthy()
  expect(within(dialog).getByRole('link', { name: 'Скачать архив' }).getAttribute('href')).toBe('/api/exports/RUN-0001?report=html')
})

it('когда все находки разобраны, разбор предлагает выгрузить отчёт', async () => {
  const decided = mockFindings.map(finding => ({ ...finding, decision: finding.decision ?? {
    decision_id: finding.finding_id.replace('FND-', 'DEC-'), run_id: 'RUN-0001', finding_id: finding.finding_id,
    action: 'reject' as const, user: 'expert', original_text: null, at: '2026-12-06T10:00:00+03:00',
  } }))
  mockFinishedRun(decided)
  showPage('/findings?run=RUN-0001&finding=FND-0003')
  const finish = await screen.findByRole('status', { name: 'Разбор завершён' })
  expect(finish.textContent).toContain('Все находки разобраны')
  fireEvent.click(within(finish).getByRole('button', { name: 'Выгрузить отчёт' }))
  expect(screen.getByRole('dialog', { name: 'Выгрузка отчёта' })).toBeTruthy()
})

it('пока есть открытые находки, баннера о завершении нет', async () => {
  mockFinishedRun()
  showPage('/findings?run=RUN-0001&finding=FND-0003')
  expect(await screen.findByText(/Находка 3 из 15/)).toBeTruthy()
  expect(screen.queryByRole('status', { name: 'Разбор завершён' })).toBeNull()
})

it('после графиков идут «Что дальше?», затем пары документов, затем типы расхождений', async () => {
  mockFinishedRun()
  showPage()
  await screen.findByRole('region', { name: 'Что дальше?' })
  const order = screen.getAllByRole('heading', { level: 2 }).map(heading => heading.textContent)
  const position = (title: string) => order.indexOf(title)
  expect(position('Вердикты')).toBeLessThan(position('Что дальше?'))
  expect(position('Что дальше?')).toBeLessThan(position('Пары документов'))
  expect(position('Пары документов')).toBeLessThan(position('Типы расхождений'))
})
