import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import { mockAdminMetrics, mockRun } from '../api/mocks'
import { AdminPage } from './AdminPage'
import timings from '../../../eval/checkpoint/txt-timings.json'

beforeEach(() => {
  vi.spyOn(api, 'listAnalyses').mockResolvedValue([mockRun])
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function showPage(hash = '') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={['/admin' + hash]}><AdminPage /></MemoryRouter></QueryClientProvider>)
}

it('показывает три основных показателя и источники выбранного запуска на реальных PDF', async () => {
  const side = { file: 'Новая.pdf', quote: 'Прежняя директива отменяется.', location: 'стр. 2' }
  const report = { id: 'real-run', title: 'Прямые отмены директив Росавиации', source_kind: 'original_pdf' as const,
    documents: 4, evaluated_at: mockAdminMetrics.generated_at, revision: '', gold_sha256: 'a'.repeat(64),
    scope: 'Учитываются прямые отмены между выбранными директивами.', tp: 1, fp: 0, fn: 1,
    cases: [
      { outcome: 'tp' as const, label: 'Новая → прежняя', left: side, right: side, expected: 'Прямая отмена', observed: 'Найдена пара' },
      { outcome: 'fn' as const, label: 'Пропущенная связь', left: side, right: side, expected: 'Ожидалась отмена', observed: 'Карточки нет' },
    ] }
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({ ...mockAdminMetrics, run_benchmark: report,
    pipeline: { ...mockAdminMetrics.pipeline, findings_by_verdict: { version: 1, conflict: 2 } } })
  showPage('?run=RUN-0001')
  const summary = within(await screen.findByRole('region', { name: 'Показатели проверки' }))
  expect(within(summary.getByLabelText('Основные показатели')).getAllByRole('term').map(term => term.textContent))
    .toEqual(['Находки', 'Точность', 'Полнота'])
  expect(summary.getByText('100 %', { selector: 'strong' })).toBeTruthy()
  expect(summary.getByText('50 %', { selector: 'strong' })).toBeTruthy()
  expect(summary.getByText('1 из 1 выданной пары с отменой')).toBeTruthy()
  expect(summary.getByText('1 из 2 отмен по разметке')).toBeTruthy()
  expect(summary.getByText('3', { selector: 'strong' })).toBeTruthy()
  expect(summary.getByRole('link', { name: 'Открыть список находок' }).getAttribute('href')).toBe('/findings?run=RUN-0001')
  expect(summary.getByText('Исходные документы')).toBeTruthy()
  expect(summary.getByText('Прямые отмены директив Росавиации')).toBeTruthy()
  expect(summary.getByText('Подтверждено 1 · Ложных тревог 0 · Пропущено 1')).toBeTruthy()
  fireEvent.click(summary.getByText('Разобрать пары (2)'))
  fireEvent.change(summary.getByRole('combobox', { name: 'Пара документов' }), { target: { value: '1' } })
  expect(summary.getByText('Ожидалась отмена')).toBeTruthy()
  expect(screen.queryByRole('region', { name: 'LLM' })).toBeNull()
})

it('показывает числовые расхождения комплекта эксперта и открывает текст именно этой проверки', async () => {
  const left = { file: 'Порядок.md', location: 'п. 2', quote: '12 мм', url: '/api/documents/DOC-043/text?run_id=RUN-0001' }
  const right = { file: 'Инструкция.md', location: 'п. 3', quote: '15 мм' }
  const benchmark = { id: 'run-organizer-pairs', title: 'Числовые расхождения в комплекте организатора',
    source_kind: 'organizer_pack' as const, documents: 8, evaluated_at: mockAdminMetrics.generated_at,
    revision: '', gold_sha256: 'b'.repeat(64), scope: 'Пары числовых требований в разных файлах.',
    tp: 1, fp: 0, fn: 1, cases: [
      { outcome: 'tp' as const, label: 'Толщина', left, right, expected: 'Пороги различаются', observed: 'Карточка FND-0001 сообщает о конфликте.' },
      { outcome: 'fn' as const, label: 'Масса', left, right, expected: 'Пороги различаются', observed: 'Пара пропущена' },
    ] }
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({ ...mockAdminMetrics, run_benchmark: benchmark })
  const read = vi.spyOn(api, 'getDocumentText').mockResolvedValue({ doc_id: 'DOC-043', clauses: [], source_text: 'Пункт 2. Толщина 12 мм.' })
  showPage('?run=RUN-0001')
  const panel = within(await screen.findByRole('region', { name: 'Показатели проверки' }))
  expect(panel.getByText('1 из 1 выданной карточки конфликта')).toBeTruthy()
  expect(panel.getByText('1 из 2 расхождений по разметке')).toBeTruthy()
  expect(panel.getByText(/Разметку составила команда/)).toBeTruthy()
  expect(panel.queryByText(/директив|исходных PDF|отмен по разметке/)).toBeNull()
  fireEvent.click(panel.getByText('Разобрать пары (2)'))
  expect(panel.getByText('12 мм')).toBeTruthy()
  expect(panel.getByText('15 мм')).toBeTruthy()
  expect(read).not.toHaveBeenCalled()
  fireEvent.click(panel.getByText('Открыть текст из проверки'))
  expect(await panel.findByText('Пункт 2. Толщина 12 мм.')).toBeTruthy()
  expect(read).toHaveBeenCalledWith('DOC-043', 'RUN-0001')
})

it('показывает ответ из кэша отдельно от вызовов провайдера', async () => {
  const { llm } = mockAdminMetrics
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({
    ...mockAdminMetrics,
    llm: { ...llm, calls: 0, cache_hits: 1,
      by_task: [{ task: 'explanation', calls: 0, cache_hits: 1, failures: 0 }] },
  })
  showPage('#llm')
  const panel = within(await screen.findByRole('region', { name: 'LLM' }))
  expect(panel.getByRole('columnheader', { name: 'Из кэша' })).toBeTruthy()
  expect(panel.getByRole('row', { name: 'Перефраз правки 0 0 1' })).toBeTruthy()
})

it('показывает раздельно точность и полноту на регрессионном наборе', async () => {
  const report = mockAdminMetrics.quality[0]
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({
    ...mockAdminMetrics,
    quality: [{ ...report, overall: { type: null, tp: 3, fp: 1, fn: 2, precision: 0.75, recall: 0.6, f1: 0.6667 } }],
  })
  showPage('#regression')
  const regression = await screen.findByRole('region', { name: 'Регрессионные тесты на синтетике' })
  const scores = within(regression)
  expect(scores.getByText('set_A')).toBeTruthy()
  expect(scores.getByText('75 %', { selector: 'strong' })).toBeTruthy()
  expect(scores.getByText('3 из 4 выданных')).toBeTruthy()
  expect(scores.getByText('60 %', { selector: 'strong' })).toBeTruthy()
  expect(scores.getByText('3 из 5 эталонных')).toBeTruthy()
})

it('показывает долю по размеченным случаям каждого корпуса, наблюдения и границы оценки', async () => {
  const dataset = {
    id: 'public-a', dataset: 'Выборка авиационных правил', documents: 4, pages: 28, gold_sha256: 'a'.repeat(64),
    scope: 'Эксперт разметил четыре ссылки в отдельных пунктах.',
    measures: [
      { label: 'Найденные ссылки', matched: 3, total: 4, description: 'Сверены конкретные пункты в обеих редакциях.' },
      { label: 'Среди отмен', matched: 0, total: 2, description: 'Совпадение ссылки и пункта об отмене.' },
      { label: 'Чистые сканы', matched: 0, total: 0, description: 'Страницы без текстового слоя.' },
    ],
    examples: [{ label: 'Редакция 2', expected: 'Явная ссылка на изменение', observed: 'Выдана прежняя редакция' }],
  }
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({
    ...mockAdminMetrics, quality: [], evidence: { evaluated_at: '2026-12-06T10:00:00Z', revision: '777aaaa', llm_mode: 'off',
      datasets: [dataset, { ...dataset, id: 'public-b', dataset: 'Другой комплект', measures: [], examples: [] }] },
  })
  showPage('#document-evidence')
  const study = await screen.findByRole('region', { name: dataset.dataset })
  expect(within(study).getByText(dataset.scope)).toBeTruthy()
  expect(within(study).getByText('3 из 4')).toBeTruthy()
  expect(within(study).getByText('75 %', { selector: 'strong' })).toBeTruthy()
  expect(within(study).getByText('0 %', { selector: 'strong' })).toBeTruthy()
  expect(within(study).getByText('Нет наблюдений')).toBeTruthy()
  expect(within(study).getByText(dataset.examples[0].observed)).toBeTruthy()
  expect(screen.getByRole('region', { name: 'Другой комплект' })).toBeTruthy()
  expect(screen.getByText('777aaaa')).toBeTruthy()
})

it('показывает отсутствие оценок на реальных документах отдельно от регрессии', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({ ...mockAdminMetrics, evidence: null })
  showPage('#document-evidence')
  expect(await screen.findByText('Результаты проверки на реальных документах пока недоступны.')).toBeTruthy()
  expect(screen.getByText('set_A')).toBeTruthy()
})

it('показывает конвейер, LLM и решения последнего запуска', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue(mockAdminMetrics)
  showPage('#pipeline')
  expect(await screen.findByRole('region', { name: 'Конвейер' })).toBeTruthy()
  expect(screen.getByRole('region', { name: 'LLM' })).toBeTruthy()
  expect(screen.getByRole('region', { name: 'Решения эксперта' })).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Открыть журнал решений' }).getAttribute('href')).toBe('/journal?run=RUN-0001')
})

it('показывает медиану и границы по всем семи замерам каждого размера загрузки', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue(mockAdminMetrics)
  showPage('#speed')
  const speed = within(await screen.findByRole('region', { name: 'Время обработки TXT' }))
  expect(screen.getByRole('link', { name: 'Тест скорости TXT' }).getAttribute('href')).toBe('/admin?run=RUN-0001#speed')
  expect(speed.getByText('28 замеров')).toBeTruthy()
  const ms = (value: number) => value.toLocaleString('ru-RU', { minimumFractionDigits: 1, maximumFractionDigits: 1 })
  for (const files of [2, 5, 10, 16]) {
    const times = timings.runs.filter(run => run.files === files).map(run => run.total_ms).sort((a, b) => a - b)
    expect(times.length).toBe(7)
    const row = speed.getByText(String(files), { selector: 'dt' }).parentElement!
    expect(within(row).getByText(ms(times[3]) + ' мс')).toBeTruthy()
    expect(within(row).getByText(ms(times[0]) + '–' + ms(times[6]) + ' мс')).toBeTruthy()
  }
})

it('подсказывает запустить make eval, если метрик качества нет', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({ ...mockAdminMetrics, quality: [] })
  showPage('#regression')
  expect(await screen.findByText(/make eval/)).toBeTruthy()
})

it('показывает актуальный запуск и отсутствие измерений качества', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({
    ...mockAdminMetrics, run_id: 'RUN-0077', quality: [],
  })
  vi.mocked(api.listAnalyses).mockResolvedValue([{ ...mockRun, run_id: 'RUN-0077' }])
  showPage('#regression')
  const run = await screen.findByRole('link', { name: 'Открыть результаты RUN-0077' })
  expect(run.getAttribute('href')).toBe('/findings?run=RUN-0077')
  expect(await screen.findByText(/Для оценки синтетических наборов/)).toBeTruthy()
})

it('считает точность и полноту по четырём исходам контрольных пар', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({
    ...mockAdminMetrics, evidence: null, quality: [], controlled: {
      dataset: 'Контрольные пары', scope: 'Изолированные проверки одного требования.',
      evaluated_at: '2026-12-06T10:00:00Z', revision: '777aaaa', positives: 5, negatives: 3, tp: 3, fn: 2, fp: 1, tn: 2,
    },
  })
  showPage('#controlled-pairs')
  const controlled = within(await screen.findByRole('region', { name: 'Проверка обнаружения противоречий' }))
  expect(controlled.getByText('75 %', { selector: 'strong' })).toBeTruthy()
  expect(controlled.getByText('60 %', { selector: 'strong' })).toBeTruthy()
  const matrix = within(controlled.getByRole('table', { name: 'Исходы контрольных пар' }))
  expect(matrix.getByRole('row', { name: /Есть конфликт/ }).textContent).toBe('Есть конфликт32')
  expect(matrix.getByRole('row', { name: /Нет конфликта/ }).textContent).toBe('Нет конфликта12')
})

it('не делит на ноль, если на контрольных парах не было положительных примеров', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({
    ...mockAdminMetrics, evidence: null, quality: [], controlled: {
      dataset: 'Контрольные пары', scope: 'Отрицательные примеры.',
      evaluated_at: '2026-12-06T10:00:00Z', revision: '777aaaa', positives: 0, negatives: 2, tp: 0, fn: 0, fp: 1, tn: 1,
    },
  })
  showPage('#controlled-pairs')
  const controlled = within(await screen.findByRole('region', { name: 'Проверка обнаружения противоречий' }))
  expect(controlled.getByText('0 %', { selector: 'strong' })).toBeTruthy()
  expect(controlled.getByText('Нет наблюдений')).toBeTruthy()
})

it('показывает в эталонных корпусах проверенные пары и позволяет сверить документы отдельного пропуска', async () => {
  const cases = (['tp', 'tp', 'fn', 'fp'] as const).map((outcome, index) => ({
    outcome, label: 'Пара ' + (index + 1),
    left: { file: 'Первая редакция.pdf', location: 'стр. 2', quote: 'Пункт A', url: 'https://example.org/a.pdf#page=2' },
    right: { file: 'Вторая редакция.pdf', location: 'стр. 4', quote: 'Пункт Б' },
    expected: 'Есть ссылка в пункте ' + (index + 1), observed: 'Найден ответ ' + (index + 1),
  }))
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({
    ...mockAdminMetrics, benchmarks: [{
      id: 'public-directives', title: 'Отмены директив', source_kind: 'original_pdf',
      documents: 4, evaluated_at: '2026-12-06T10:00:00Z', revision: 'abcdef1', gold_sha256: 'a'.repeat(64),
      scope: 'Учитываем прямую ссылку на документ.', tp: 2, fp: 1, fn: 1, cases,
    }],
  })
  showPage('#benchmarks')
  const card = within(await screen.findByRole('region', { name: 'Отмены директив' }))
  expect(card.getAllByText('66,7 %')).toHaveLength(2)
  expect(card.getByText('2 из 3 выданных пар')).toBeTruthy()
  expect(card.getByText('2 из 3 эталонных пар')).toBeTruthy()
  expect(screen.queryByRole('region', { name: 'LLM' })).toBeNull()
  fireEvent.click(card.getByRole('button', { name: 'Ложных тревог 1' }))
  expect(card.getByText('Есть ссылка в пункте 4')).toBeTruthy()
  fireEvent.click(card.getByRole('button', { name: 'Пропущено 1' }))
  expect((card.getByRole('combobox', { name: 'Пара документов' }) as HTMLSelectElement).value).toBe('2')
  fireEvent.change(card.getByRole('combobox', { name: 'Пара документов' }), { target: { value: '2' } })
  expect(card.getByText('Есть ссылка в пункте 3')).toBeTruthy()
  expect(card.getByText('Найден ответ 3')).toBeTruthy()
  expect(card.getByText('Пункт A')).toBeTruthy()
  expect(card.getByText('Пункт Б')).toBeTruthy()
  expect(card.getByText('стр. 2')).toBeTruthy()
  expect(card.getByRole('link', { name: 'Открыть PDF · Первая редакция.pdf' }).getAttribute('href')).toBe('https://example.org/a.pdf#page=2')
  expect(card.getByText('Вторая редакция.pdf')).toBeTruthy()
  fireEvent.click(screen.getByRole('link', { name: 'Технические показатели' }))
  expect(screen.getByRole('region', { name: 'Решения эксперта' })).toBeTruthy()
})

it('показывает отсутствие вызовов и решений без таблиц с фиктивными нулями', async () => {
  const llm = { ...mockAdminMetrics.llm, calls: 0, cache_hits: 0, rejected_by_verifier: 0, by_task: [] }
  const decisions = { accepted: 0, rejected: 0, edited: 0, by_rule: [] }
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({ ...mockAdminMetrics, llm, decisions })
  showPage('#pipeline')
  const llmPanel = within(await screen.findByRole('region', { name: 'LLM' }))
  expect(llmPanel.getByText('Для этой проверки вызовов модели не зарегистрировано.')).toBeTruthy()
  expect(llmPanel.queryByRole('table')).toBeNull()
  expect(screen.getByText('В журнале этой проверки пока нет решений.')).toBeTruthy()
})

it('при пустой выдаче различает неопределённую точность и измеренную нулевую полноту', async () => {
  const side = { file: 'Порядок.md', location: 'п. 2', quote: 'Проверка из контрольного комплекта', url: '/api/admin/benchmark-sources/' + 'a'.repeat(64) + '.md' }
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({
    ...mockAdminMetrics, benchmarks: [{
      id: 'control', title: 'Пары пунктов', source_kind: 'organizer_pack',
      documents: 2, evaluated_at: '2026-12-06T10:00:00Z', revision: 'abcdef1', gold_sha256: 'b'.repeat(64),
      scope: 'Пункты разных файлов.', tp: 0, fp: 0, fn: 1,
      cases: [{ outcome: 'fn', label: 'Два срока', left: side, right: side, expected: 'Есть расхождение', observed: 'Пропуск' }],
    }],
  })
  showPage('#benchmarks')
  const card = within(await screen.findByRole('region', { name: 'Пары пунктов' }))
  expect(card.getByText('Система не выдала пар')).toBeTruthy()
  expect(card.getByText('0 из 1 эталонной пары')).toBeTruthy()
  expect(card.getByText('0 %')).toBeTruthy()
  expect(card.getByText('Не определена')).toBeTruthy()
  expect(card.getByText('Учебный комплект организатора')).toBeTruthy()
  fireEvent.click(card.getByRole('button', { name: 'Пропущено 1' }))
  expect(card.getAllByRole('link', { name: 'Открыть исходник · Порядок.md' })[0].getAttribute('href')).toBe(side.url)
})

it('открывает факты выбранной проверки и загружает другую проверку при переключении', async () => {
  const older = { ...mockRun, run_id: 'RUN-0041' }
  const newer = { ...mockRun, run_id: 'RUN-0042' }
  vi.mocked(api.listAnalyses).mockResolvedValue([newer, older])
  const getMetrics = vi.spyOn(api, 'getAdminMetrics').mockImplementation(async (runId?: string) => ({
    ...mockAdminMetrics, run_id: runId ?? newer.run_id,
    pipeline: { ...mockAdminMetrics.pipeline, findings_by_verdict: { conflict: runId === older.run_id ? 12 : 23 } },
  }))
  showPage('?run=RUN-0041')
  const findings = await screen.findByText('Находки', { selector: 'dt' })
  expect(findings.nextElementSibling?.querySelector('strong')?.textContent).toBe('12')
  expect(getMetrics).toHaveBeenCalledWith(older.run_id)
  expect(screen.getByText(/Точность и полнота неизвестны/)).toBeTruthy()
  expect(screen.queryByRole('heading', { name: 'Точность и полнота поиска' })).toBeNull()
  const selector = screen.getByRole('combobox', { name: 'Проверка' })
  fireEvent.change(selector, { target: { value: newer.run_id } })
  expect(await screen.findByRole('link', { name: 'Открыть результаты RUN-0042' })).toBeTruthy()
  expect((await screen.findByText('Находки', { selector: 'dt' })).nextElementSibling?.querySelector('strong')?.textContent).toBe('23')
  expect(getMetrics).toHaveBeenCalledWith(newer.run_id)
  expect(screen.getByRole('link', { name: 'Контрольные испытания' }).getAttribute('href')).toBe('/admin?run=RUN-0042#benchmarks')
})

it('не выводит сводку или проценты по чужим примерам, пока проверок нет', async () => {
  vi.mocked(api.listAnalyses).mockResolvedValue([])
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({ ...mockAdminMetrics, run_id: null,
    pipeline: { ...mockAdminMetrics.pipeline, runs_total: 0, last_run: null, stage_timings: [] } })
  showPage()
  expect(await screen.findByText('Проверок документов пока нет.')).toBeTruthy()
  expect(screen.queryByRole('region', { name: 'LLM' })).toBeNull()
  expect(screen.queryByRole('heading', { name: 'Точность и полнота поиска' })).toBeNull()
  expect(screen.getByRole('link', { name: 'Контрольные испытания' })).toBeTruthy()
})

it('при ошибке запроса явной проверки позволяет выбрать другую и не подставляет чужие метрики', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockImplementation(async (runId?: string) => {
    if (runId === 'unknown') throw new Error('Проверка не найдена')
    return mockAdminMetrics
  })
  showPage('?run=unknown')
  expect((await screen.findByRole('alert')).textContent).toContain('Проверка не найдена')
  expect(screen.queryByRole('region', { name: 'Показатели проверки' })).toBeNull()
  fireEvent.change(screen.getByRole('combobox', { name: 'Проверка' }), { target: { value: mockRun.run_id } })
  expect(await screen.findByRole('region', { name: 'Показатели проверки' })).toBeTruthy()
})

it('дожидается завершения анализа и загружает его метрики без перезагрузки страницы', async () => {
  vi.mocked(api.listAnalyses).mockResolvedValueOnce([{ ...mockRun, status: 'queued' }]).mockResolvedValue([mockRun])
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue(mockAdminMetrics)
  showPage()
  expect(await screen.findByText(/Проверка в очереди/)).toBeTruthy()
  expect(screen.queryByRole('region', { name: 'Показатели проверки' })).toBeNull()
  expect(await screen.findByRole('region', { name: 'Показатели проверки' }, { timeout: 3500 })).toBeTruthy()
  expect(api.getAdminMetrics).toHaveBeenCalledWith(mockRun.run_id)
})

it('показывает текущую оценку по её собственным TP, FP и FN', async () => {
  const report = { ...mockAdminMetrics.quality[0],
    overall: { type: null, tp: 3, fp: 2, fn: 1, precision: 0.6, recall: 0.75, f1: 0.6667 } }
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({ ...mockAdminMetrics, run_quality: report })
  showPage('?run=RUN-0001')
  const scores = within(await screen.findByRole('region', { name: 'Показатели проверки' }))
  expect(scores.getByText('60 %', { selector: 'strong' })).toBeTruthy()
  expect(scores.getByText('3 из 5 выданных карточек')).toBeTruthy()
  expect(scores.getByText('75 %', { selector: 'strong' })).toBeTruthy()
  expect(scores.getByText('3 из 4 эталонных карточек')).toBeTruthy()
})

it('восстанавливает доступные счётчики для готовой проверки без сохранённого RunCounts', async () => {
  vi.spyOn(api, 'getAdminMetrics').mockResolvedValue({ ...mockAdminMetrics,
    pipeline: { ...mockAdminMetrics.pipeline, last_run: null, findings_by_verdict: { conflict: 2, compatible: 1 } } })
  showPage('?run=RUN-0001#pipeline')
  const pipeline = within(await screen.findByRole('region', { name: 'Конвейер' }))
  expect(pipeline.getByText('Документы', { selector: 'dt' }).nextElementSibling?.textContent).toBe(String(mockRun.doc_ids.length))
  expect(pipeline.getByText('Находки', { selector: 'dt' }).nextElementSibling?.textContent).toBe('3')
  expect(pipeline.queryByText('Блоки текста')).toBeNull()
})
