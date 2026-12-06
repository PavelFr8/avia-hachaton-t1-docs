import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, useMocks } from '../api/client'
import { analysisFailureText, RUN_STATUS_LABELS, SEVERITY_LABELS, TYPE_LABELS, VERDICT_LABELS } from '../api/labels'
import type { Document, Finding } from '../api/types'
import { ExportDialog } from '../components/ExportDialog'
import { FindingCard } from '../components/FindingCard'
import { RequirementGroups } from '../components/RequirementGroups'
import { FindingsTable } from '../components/FindingsTable'
import { findingSubject } from '../components/reviewPresentation'
import { DEFAULT_SORT, orderFindings, type Sort } from '../findings/sort'
import { scopeFindings, summarize } from '../findings/summary'
import '../styles/review-studio.css'

const FILTER_KEYS = ['status', 'verdict', 'type', 'severity', 'doc', 'q'] as const
const STATUS_OPTIONS = { open: 'Требуют решения', done: 'Решённые' }

function Select({ name, label, value, options, onChange }: {
  name: string; label: string; value: string; options: Record<string, string>; onChange: (key: string, value: string) => void
}) {
  return <label className="erp-filter">{label}
    <select value={value} onChange={event => onChange(name, event.target.value)}>
      <option value="">Все</option>
      {Object.entries(options).map(([key, text]) => <option key={key} value={key}>{text}</option>)}
    </select>
  </label>
}

export function FindingsPage() {
  const [params, setParams] = useSearchParams()
  const runs = useQuery({ queryKey: ['analyses'], queryFn: api.listAnalyses })
  const runId = params.get('run') ?? [...(runs.data ?? [])].sort((a, b) => b.run_id.localeCompare(a.run_id))[0]?.run_id
  const run = useQuery({
    queryKey: ['analysis', runId], queryFn: () => api.getAnalysis(runId!), enabled: Boolean(runId),
    refetchInterval: query => query.state.data && ['done', 'failed'].includes(query.state.data.status) ? false : 1000,
  })
  const documents = useQuery({
    queryKey: ['run-documents', runId], queryFn: () => api.listDocuments(runId!), enabled: run.data?.status === 'done',
  })
  const findings = useQuery({
    queryKey: ['findings', runId], queryFn: () => api.listFindings(runId!), enabled: run.data?.status === 'done',
  })
  const [sort, setSort] = useState<Sort>(DEFAULT_SORT)
  const [exportOpen, setExportOpen] = useState(false)
  const detailPanel = useRef<HTMLElement>(null)
  const detail = params.get('finding')
  const scenario = params.get('scenario')
  const backToScenario = scenario && runId
    ? '/scenarios?' + new URLSearchParams({ scenario, run: runId })
    : null

  useEffect(() => {
    // На узком экране карточка заменяет таблицу: поднимаемся к её началу.
    if (detail && window.matchMedia?.('(max-width: 720px)').matches) detailPanel.current?.scrollIntoView?.()
  }, [detail])

  function update(changes: Record<string, string | null>) {
    const next = new URLSearchParams(params)
    if (runId) next.set('run', runId)
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value)
      else next.delete(key)
    }
    setParams(next, { replace: true })
  }
  const changeFilter = (key: string, value: string) => update({ [key]: value, finding: null })
  const resetFilters = () => update(Object.fromEntries([...FILTER_KEYS, 'finding'].map(key => [key, null])))
  const select = (finding?: Finding) => update({ finding: finding?.finding_id ?? null })

  const status = run.data?.status
  const error = runs.error ?? run.error ?? documents.error ?? findings.error
  if (error) return <section className="studio-review erp-page"><p role="alert">Не удалось загрузить данные. {error.message}</p><Link to="/history">Мои проверки</Link></section>
  if (runs.isLoading) return <section className="studio-review erp-page"><p role="status">Загружаем результаты…</p></section>
  if (!runId) return <section className="studio-review erp-page"><div className="rv-empty"><h1>Проверка документов</h1><p>Загрузите документы и запустите первый анализ.</p><Link className="rv-btn rv-primary" to="/documents">Загрузить документы</Link> <Link className="rv-btn" to="/documents">Попробовать на примере</Link></div></section>

  const list = findings.data ?? []
  const byId: Record<string, Document> = Object.fromEntries((documents.data ?? []).map(d => [d.doc_id, d]))
  const runDocuments = (run.data?.doc_ids ?? []).map(id => byId[id]).filter(Boolean)
  const numberOf = (finding: Finding) => list.indexOf(finding) + 1
  const visible = orderFindings(scopeFindings(list, params, byId), numberOf, sort).map(row => row.finding)
  const selected = list.find(f => f.finding_id === detail)
  const position = selected ? visible.indexOf(selected) : -1
  const totals = summarize(list, byId)
  const canExport = status === 'done' && !useMocks
  const allDecided = list.length > 0 && list.every(f => f.decision)
  const showGroups = params.get('view') === 'groups' && !selected
  const filtered = FILTER_KEYS.some(key => params.get(key))

  return <section className={'studio-review erp-page' + (selected ? ' erp-has-detail' : '')} aria-labelledby="findings-title">
    <div className="erp-titlebar">
      <Link to={backToScenario ?? '/history'} className="erp-back" aria-label={backToScenario ? 'К тестовому прогону' : 'Мои проверки'}>‹</Link>
      <h1 id="findings-title">Результаты проверки {runId}</h1>
      <span className="erp-meta">{run.data && `Документов: ${run.data.doc_ids.length}`}{status && ` · ${RUN_STATUS_LABELS[status]}`}</span>
    </div>
    <div className="erp-toolbar" role="toolbar" aria-label="Действия с проверкой">
      <Link className="erp-btn erp-primary" to="/documents">＋ Новая проверка</Link>
      {canExport && <button type="button" className="erp-btn" onClick={() => setExportOpen(true)}>Выгрузить</button>}
      <button type="button" className="erp-btn" onClick={() => { void run.refetch(); void findings.refetch() }}>Обновить</button>
      {status === 'done' && (run.data?.doc_ids.length ?? 0) >= 2 && <Link className="erp-btn"
        to={'/findings?' + new URLSearchParams({ run: runId, view: showGroups ? 'all' : 'groups', ...(scenario && { scenario }) })}>
        {showGroups ? 'К списку находок' : 'По требованиям'}
      </Link>}
      <p className="erp-note">Материал для проверки экспертом. Вердикт и приоритет рассчитаны по правилам, решение принимает эксперт.</p>
    </div>
    {status === 'failed' && <p role="alert" className="erp-alert">{analysisFailureText(run.data?.error)}</p>}
    {(!status || !['done', 'failed'].includes(status)) && <p role="status" className="erp-alert">Идёт анализ{run.data?.stage && ` · ${run.data.stage}`}</p>}
    {status === 'done' && findings.isLoading && <p role="status" className="erp-alert">Загружаем находки…</p>}
    {status === 'done' && !showGroups && findings.isSuccess && list.length === 0 && <div className="rv-empty"><h2>Расхождений не найдено</h2>
      <p>Правила не нашли противоречий между документами.</p><Link className="rv-btn" to="/documents">К документам</Link></div>}
    {status === 'done' && showGroups && <RequirementGroups key={runId} runId={runId} documents={byId} findings={list} />}
    {status === 'done' && !showGroups && list.length > 0 && <>
      {allDecided && canExport && <div className="rv-finish" role="status" aria-label="Разбор завершён">
        <p><strong>Все находки разобраны.</strong> Выгрузите отчёт вместе с согласованными копиями документов.</p>
        <button type="button" className="erp-btn erp-primary" onClick={() => setExportOpen(true)}>Выгрузить отчёт</button>
      </div>}
      <div className="erp-list">
        <div className="erp-filters" role="group" aria-label="Фильтры">
          <Select name="status" label="Статус" value={params.get('status') ?? ''} options={STATUS_OPTIONS} onChange={changeFilter} />
          <Select name="verdict" label="Вердикт" value={params.get('verdict') ?? ''} options={VERDICT_LABELS} onChange={changeFilter} />
          <Select name="type" label="Тип" value={params.get('type') ?? ''} options={TYPE_LABELS} onChange={changeFilter} />
          <Select name="severity" label="Критичность" value={params.get('severity') ?? ''} options={SEVERITY_LABELS} onChange={changeFilter} />
          <Select name="doc" label="Документ" value={params.get('doc') ?? ''} onChange={changeFilter}
            options={Object.fromEntries(runDocuments.map(d => [d.doc_id, d.file_name]))} />
          <label className="erp-filter erp-filter-search">Поиск
            <input type="search" placeholder="Объект, цитата, файл" value={params.get('q') ?? ''} onChange={event => changeFilter('q', event.target.value)} />
          </label>
          <button type="button" className="erp-btn" disabled={!filtered} onClick={resetFilters}>Сбросить фильтры</button>
        </div>
        {visible.length ? <div className="erp-grid-wrap">
          <FindingsTable findings={visible} numberOf={numberOf} documents={byId} selectedId={selected?.finding_id}
            onSelect={select} sort={sort} onSortChange={setSort} />
        </div> : <p className="erp-empty">По выбранным условиям находок нет.</p>}
        <footer className="erp-statusbar">
          <span>Показано {visible.length} из {list.length}</span>
          <span>Решено {totals.decided} из {totals.total}</span>
          <span>Противоречий: {totals.conflicts}, высокой критичности: {totals.highConflicts}</span>
        </footer>
      </div>
      {selected && <section ref={detailPanel} className="erp-detail" aria-label="Карточка находки">
        <header className="erp-detail-head">
          <button type="button" className="erp-btn erp-to-list" onClick={() => select()}>‹ К списку</button>
          <h2>{findingSubject(selected)}</h2>
          <span className="erp-meta">{position >= 0 ? `Находка ${position + 1} из ${visible.length}` : 'Находка вне фильтра'}</span>
          <div className="erp-detail-nav">
            <button type="button" className="erp-btn" disabled={position <= 0} onClick={() => select(visible[position - 1])}>‹ Предыдущая</button>
            <button type="button" className="erp-btn" disabled={position < 0 || position >= visible.length - 1} onClick={() => select(visible[position + 1])}>Следующая ›</button>
          </div>
        </header>
        <FindingCard key={runId + selected.finding_id} finding={selected} documents={byId} />
      </section>}
    </>}
    {exportOpen && runId && <ExportDialog runId={runId} hasDecisions={list.some(f => f.decision)} onClose={() => setExportOpen(false)} />}
  </section>
}
