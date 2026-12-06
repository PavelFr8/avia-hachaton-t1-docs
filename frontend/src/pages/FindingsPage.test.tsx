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

const rows = () => screen.getAllByRole('row').slice(1)
const findingIds = () => rows().map(row => row.getAttribute('data-finding'))

it('сразу показывает таблицу всех находок, без сводки и графиков', async () => {
  mockFinishedRun()
  showPage()
  const table = await screen.findByRole('table', { name: 'Результаты проверки документов' })
  expect(within(table).getAllByRole('row')).toHaveLength(1 + 15)
  expect(screen.getByRole('link', { name: 'Метрики проверки' }).getAttribute('href')).toBe('/admin?run=' + mockRun.run_id)
  expect(screen.queryByRole('img')).toBeNull()
  expect(screen.getByText('Решено 1 из 15')).toBeTruthy()
  expect(screen.getByText(/Противоречий: 8, высокой критичности: 6/)).toBeTruthy()
  expect(screen.getByText(/Материал для проверки экспертом/)).toBeTruthy()
})

it('фильтры над таблицей сужают список, «Сбросить» возвращает всё', async () => {
  mockFinishedRun()
  showPage('/findings?run=RUN-0001')
  await screen.findByRole('table', { name: 'Результаты проверки документов' })
  fireEvent.change(screen.getByRole('combobox', { name: 'Тип' }), { target: { value: 'units' } })
  expect(await screen.findAllByRole('row')).toHaveLength(1 + 2)
  fireEvent.change(screen.getByRole('combobox', { name: 'Тип' }), { target: { value: '' } })
  fireEvent.change(screen.getByRole('combobox', { name: 'Документ' }), { target: { value: 'DOC-005' } })
  expect(findingIds()).toEqual(['FND-0004', 'FND-0005', 'FND-0012', 'FND-0013', 'FND-0014'])
  fireEvent.change(screen.getByRole('combobox', { name: 'Статус' }), { target: { value: 'done' } })
  expect(screen.getByText('По выбранным условиям находок нет.')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Сбросить фильтры' }))
  expect(await screen.findAllByRole('row')).toHaveLength(1 + 15)
})

it('в документах фильтра — имена файлов', async () => {
  mockFinishedRun()
  showPage()
  const select = await screen.findByRole('combobox', { name: 'Документ' })
  expect(within(select).getAllByRole('option').map(o => o.textContent)).toEqual([
    'Все', 'doc1_normy_to.txt', 'doc2_sto_red2.txt', 'doc3_sto_red1.txt', 'doc4_reglament_rrj95.txt', 'doc5_reglament_uchastka.txt',
  ])
})

it('клик по строке открывает карточку находки под таблицей', async () => {
  mockFinishedRun()
  showPage()
  await screen.findByRole('table', { name: 'Результаты проверки документов' })
  expect(screen.queryByRole('article')).toBeNull()
  fireEvent.click(rows()[2])
  expect(await screen.findByRole('article', { name: 'FND-0003' })).toBeTruthy()
  expect(screen.getByText('Находка 3 из 15')).toBeTruthy()
  expect(rows()[2].getAttribute('aria-current')).toBe('true')
  expect(screen.getAllByRole('row')).toHaveLength(1 + 15)
})

it('из группы открывает карточку выбранной пары и возвращает к требованиям', async () => {
  mockFinishedRun()
  vi.spyOn(api, 'listRequirementGroups').mockResolvedValue([])
  showPage('/findings?run=RUN-0001&view=groups&finding=' + mockFindings[0].finding_id)
  expect(await screen.findByRole('region', { name: 'Карточка находки' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: /К списку/ }))
  expect(await screen.findByRole('region', { name: 'По требованиям' })).toBeTruthy()
})

it('стрелки ↑↓ в таблице переходят между находками', async () => {
  mockFinishedRun()
  showPage('/findings?run=RUN-0001&finding=FND-0003')
  await screen.findByRole('article', { name: 'FND-0003' })
  fireEvent.keyDown(rows()[2], { key: 'ArrowDown' })
  expect(await screen.findByRole('article', { name: 'FND-0004' })).toBeTruthy()
  fireEvent.keyDown(rows()[3], { key: 'ArrowUp' })
  fireEvent.keyDown(rows()[2], { key: 'ArrowUp' })
  expect(await screen.findByRole('article', { name: 'FND-0002' })).toBeTruthy()
})

it('кнопки «Предыдущая» и «Следующая» идут по отфильтрованному списку', async () => {
  mockFinishedRun()
  showPage('/findings?run=RUN-0001&type=units&finding=FND-0002')
  expect(await screen.findByText('Находка 1 из 2')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: /Следующая/ }))
  expect(await screen.findByText('Находка 2 из 2')).toBeTruthy()
  expect((screen.getByRole('button', { name: /Следующая/ }) as HTMLButtonElement).disabled).toBe(true)
})

it('сортировка по критичности ставит высокую наверх', async () => {
  mockFinishedRun()
  showPage()
  await screen.findByRole('table', { name: 'Результаты проверки документов' })
  const header = screen.getByRole('button', { name: 'Критичность' })
  fireEvent.click(header)
  expect(header.closest('th')?.getAttribute('aria-sort')).toBe('descending')
  expect(findingIds().slice(0, 6)).toEqual(['FND-0001', 'FND-0004', 'FND-0005', 'FND-0009', 'FND-0012', 'FND-0013'])
  fireEvent.click(header)
  expect(header.closest('th')?.getAttribute('aria-sort')).toBe('ascending')
  expect(findingIds()[0]).toBe('FND-0002')
})

it('проверка без находок: «Расхождений не найдено» и ссылка к документам', async () => {
  mockFinishedRun([])
  showPage()
  expect(await screen.findByRole('heading', { name: 'Расхождений не найдено' })).toBeTruthy()
  expect(screen.getByRole('link', { name: 'К документам' }).getAttribute('href')).toBe('/documents')
  expect(screen.queryByRole('table')).toBeNull()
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

it('в колонке «Решение» списка назван выбранный вариант: источник, новый вариант или отказ', async () => {
  const decide = (finding: Finding, action: Decision['action'], final_text?: string): Finding => ({ ...finding, decision: {
    decision_id: finding.finding_id.replace('FND-', 'DEC-'), run_id: 'RUN-0001', finding_id: finding.finding_id,
    action, user: 'expert', original_text: null, at: '2026-12-06T10:00:00+03:00', ...(final_text ? { final_text } : {}),
  } })
  const [ruleChoice, otherSource, custom, rejected] = mockFindings
  const open = mockFindings.find(finding => finding.resolution.requires_expert)!
  const pickSecond = `Принять формулировку из doc4.txt, ${otherSource.claim_b.span.clause_label}: «${otherSource.claim_b.span.quote}».`
  mockFinishedRun([
    decide(ruleChoice, 'accept'),
    decide(otherSource, 'edit', pickSecond),
    decide(custom, 'edit', 'Сверить акт с заводом-изготовителем.'),
    decide(rejected, 'reject'),
    { ...open, decision: null },
  ])
  showPage('/findings?run=RUN-0001')
  const table = await screen.findByRole('table', { name: 'Результаты проверки документов' })
  const statuses = within(table).getAllByRole('row').slice(1).map(row => row.querySelector('.erp-decision')?.textContent?.trim())
  expect(statuses).toEqual(['✓ Первый источник', '✓ Второй источник', '✎ Новый вариант', '✕ Отклонено', '⚠ Нужен эксперт'])
  expect(within(table).queryByText('Изменено')).toBeNull()
})

const undecided = () => mockFindings.map(finding => ({ ...finding, decision: null }))

it('окно выгрузки: форматы отчёта галочками, по папке на формат', async () => {
  mockFinishedRun()
  showPage()
  fireEvent.click(await screen.findByRole('button', { name: 'Выгрузить' }))
  const dialog = screen.getByRole('dialog', { name: 'Выгрузка отчёта' })
  const download = () => within(dialog).queryByRole('link', { name: 'Скачать архив' })?.getAttribute('href')
  const format = (name: RegExp) => within(dialog).getByRole('checkbox', { name }) as HTMLInputElement
  expect(format(/HTML/).checked).toBe(true)
  expect(format(/JSON/).checked).toBe(false)
  expect(download()).toBe('/api/exports/RUN-0001?report=html&include=drafts&include=diffs')
  fireEvent.click(format(/JSON/))
  fireEvent.click(format(/DOCX/))
  fireEvent.click(within(dialog).getByRole('checkbox', { name: /Изменения/ }))
  expect(download()).toBe('/api/exports/RUN-0001?report=html&report=docx&report=json&include=drafts')
  fireEvent.click(format(/HTML/))
  fireEvent.click(format(/DOCX/))
  fireEvent.click(format(/JSON/))
  expect(download()).toBeUndefined()
  expect((within(dialog).getByRole('button', { name: 'Скачать архив' }) as HTMLButtonElement).disabled).toBe(true)
  expect(within(dialog).getByText('Выберите хотя бы один формат.')).toBeTruthy()
  fireEvent.click(within(dialog).getByRole('button', { name: 'Отмена' }))
  expect(screen.queryByRole('dialog')).toBeNull()
})

it('для сканов окно выгрузки предупреждает: копии не будет, только отчёт и diff', async () => {
  const scanned = mockDocuments.map((doc, index) => index === 1 ? { ...doc, file_name: 'akt_skan.pdf', ocr_pages: [2, 3] } : doc)
  mockFinishedRun()
  const listDocuments = vi.spyOn(api, 'listDocuments').mockImplementation(async runId => runId === mockRun.run_id ? scanned : [])
  showPage()
  fireEvent.click(await screen.findByRole('button', { name: 'Выгрузить' }))
  const dialog = screen.getByRole('dialog', { name: 'Выгрузка отчёта' })
  const note = await within(dialog).findByText(/akt_skan\.pdf/)
  expect(listDocuments.mock.calls.every(([runId]) => runId === mockRun.run_id)).toBe(true)
  expect(note.textContent).toContain('распознан OCR')
  expect(note.textContent).toContain('только отчёт и diff')
})

it('пока решений нет, в архив идёт только отчёт', async () => {
  mockFinishedRun(undecided())
  showPage('/findings?run=RUN-0001')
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
  expect(await screen.findByText('Находка 3 из 15')).toBeTruthy()
  expect(screen.queryByRole('status', { name: 'Разбор завершён' })).toBeNull()
})

it('при открытии без номера выбирает последний запуск после RUN-9999 и сохраняет контекст метрик', async () => {
  mockFinishedRun([])
  const latest = { ...mockRun, run_id: 'RUN-10000', created_at: '2026-12-06T15:00:00Z' }
  vi.mocked(api.listAnalyses).mockResolvedValue([{ ...mockRun, run_id: 'RUN-9999' }, latest])
  vi.mocked(api.getAnalysis).mockResolvedValue(latest)
  showPage('/findings')
  expect(await screen.findByRole('heading', { name: 'Результаты проверки RUN-10000' })).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Метрики проверки' }).getAttribute('href')).toBe('/admin?run=RUN-10000')
})
