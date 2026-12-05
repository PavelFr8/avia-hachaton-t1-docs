import { useMutation, useQuery } from '@tanstack/react-query'
import { lazy, Suspense, useEffect, useRef } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, type ExportFormat, useMocks } from '../api/client'
import { analysisFailureText, RUN_STATUS_LABELS, SEVERITY_LABELS, TYPE_LABELS, VERDICT_LABELS } from '../api/labels'
import type { Document } from '../api/types'
import { FindingCard } from '../components/FindingCard'
import { FindingList, FindingStatus } from '../components/FindingList'
import { ZipExportPanel } from '../components/ZipExportPanel'
import { findingSubject } from '../components/reviewPresentation'
import { scopeFindings, summarize } from '../findings/summary'
import '../styles/review-studio.css'

const RunDashboard = lazy(() => import('../components/RunDashboard').then(m => ({ default: m.RunDashboard })))

const exportFormats: ExportFormat[] = ['json', 'html', 'docx']

export function FindingsPage() {
  const [params, setParams] = useSearchParams()
  const runs = useQuery({ queryKey: ['analyses'], queryFn: api.listAnalyses })
  const documents = useQuery({ queryKey: ['documents'], queryFn: api.listDocuments })
  const runId = params.get('run') ?? [...(runs.data ?? [])].sort((a, b) => b.run_id.localeCompare(a.run_id))[0]?.run_id
  const run = useQuery({
    queryKey: ['analysis', runId], queryFn: () => api.getAnalysis(runId!), enabled: Boolean(runId),
    refetchInterval: query => query.state.data && ['done', 'failed'].includes(query.state.data.status) ? false : 1000,
  })
  const findings = useQuery({
    queryKey: ['findings', runId], queryFn: () => api.listFindings(runId!), enabled: run.data?.status === 'done',
  })
  const list = findings.data ?? []
  const byId: Record<string, Document> = Object.fromEntries((documents.data ?? []).map(d => [d.doc_id, d]))
  const locationFor = (id?: string) => {
    const next = new URLSearchParams(params)
    if (runId) next.set('run', runId)
    if (id) next.set('finding', id)
    else next.delete('finding')
    return '/findings?' + next
  }
  // Вид: finding → студия; type или view=all → список; иначе сводка.
  const showList = Boolean(params.get('type')) || params.get('view') === 'all'
  function change(key: string, value: string) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    if (showList && !next.get('type')) next.set('view', 'all')
    next.delete('finding')
    setParams(next, { replace: key === 'q' })
  }
  const queue = useRef<HTMLElement>(null)
  const detail = params.get('finding')
  useEffect(() => {
    const nav = queue.current
    const active = nav?.querySelector('[aria-current="page"]')
    if (!nav || !active) return
    const area = nav.getBoundingClientRect()
    const item = active.getBoundingClientRect()
    if (item.left < area.left) nav.scrollLeft += item.left - area.left
    if (item.right > area.right) nav.scrollLeft += item.right - area.right
    if (item.top < area.top) nav.scrollTop += item.top - area.top
    if (item.bottom > area.bottom) nav.scrollTop += item.bottom - area.bottom
  }, [detail, findings.data])
  const status = run.data?.status
  const error = runs.error ?? run.error ?? documents.error ?? findings.error
  if (error) return <section className="studio-review"><p role="alert">Не удалось загрузить данные. {error.message}</p><Link to="/history">Мои проверки</Link></section>
  if (runs.isLoading) return <section className="studio-review"><p role="status">Загружаем результаты…</p></section>
  if (!runId) return <section className="studio-review"><div className="rv-empty"><h1>Проверка документов</h1><p>Загрузите документы и запустите первый анализ.</p><Link className="rv-btn rv-primary" to="/documents">Загрузить документы</Link> <Link className="rv-btn" to="/documents">Попробовать на примере</Link></div></section>

  // Охват: фильтры из адреса без статуса — по нему очередь студии, вкладки и «Разобрать».
  const scopeParams = new URLSearchParams(params)
  scopeParams.delete('status')
  const scope = scopeFindings(list, scopeParams, byId)
  const picked = list.find(f => f.finding_id === detail)
  const queueList = picked && !scope.includes(picked) ? list : scope
  const index = queueList.findIndex(f => f.finding_id === detail)
  const selected = queueList[index]
  const done = queueList.filter(f => f.decision).length
  const progress = <progress className="rv-progress" value={done} max={Math.max(1, queueList.length)} aria-label={`Решено ${done} из ${queueList.length}`} />
  if (detail && selected) return <section className="studio-review">
    <nav className="rv-crumb" aria-label="Навигация по проверке"><Link to={locationFor()}>‹ &nbsp; К результатам</Link><span>Проверка {runId}</span></nav>
    <h1>{findingSubject(selected)}</h1>
    <div className="rv-meta"><FindingStatus finding={selected}/><span>Находка {index + 1} из {queueList.length}</span><span>{VERDICT_LABELS[selected.verdict]}</span>{selected.claim_a.entity && <span>{selected.claim_a.entity}</span>}</div>
    <div className="rv-workspace">
      <aside className="rv-queue" aria-label="Находки проверки">
        <div className="rv-queue-heading"><h2>Находки</h2><p>Решено {done} из {queueList.length}</p>{progress}</div>
        <nav ref={queue} aria-label="Переход к находке">{queueList.map((f, i) => <Link key={f.finding_id} to={locationFor(f.finding_id)} aria-current={f === selected ? 'page' : undefined}>
          <span>{i + 1}</span><strong>{findingSubject(f)}</strong>{f.decision && <b aria-label="Решено">✓</b>}
        </Link>)}</nav>
      </aside>
      <div className="rv-inspect">
        <FindingCard key={runId + selected.finding_id} finding={selected} documents={byId} />
        <nav className="rv-pagination" aria-label="Порядок разбора">
          {index > 0 ? <Link to={locationFor(queueList[index - 1].finding_id)}>‹ &nbsp; Предыдущее</Link> : <span/>}
          {index < queueList.length - 1 ? <Link to={locationFor(queueList[index + 1].finding_id)}>Следующее &nbsp; ›</Link> : <Link to={locationFor()}>К результатам &nbsp; ›</Link>}
        </nav>
      </div>
    </div>
  </section>

  const tab = params.get('status') ?? 'all'
  const facets = [['verdict', 'Вердикт', VERDICT_LABELS], ['type', 'Тип', TYPE_LABELS], ['severity', 'Критичность', SEVERITY_LABELS]] as const
  const next = scope.find(f => !f.decision) ?? scope[0]
  const runUrl = (extra: Record<string, string> = {}) => '/findings?' + new URLSearchParams({ run: runId, ...extra })
  const typeUrl = (type: string) => runUrl({ type })
  const reviewUrl = (type?: string) => {
    const pool = type ? list.filter(f => f.type === type) : list
    const first = pool.find(f => !f.decision) ?? pool[0]
    return runUrl({ ...type && { type }, ...first && { finding: first.finding_id } })
  }
  return <section className="studio-review">
    <nav className="rv-crumb" aria-label="Навигация по проверке">{showList ? <Link to={runUrl()}>‹ &nbsp; К сводке</Link> : <Link to="/history">‹ &nbsp; Мои проверки</Link>}</nav>
    <header className="rv-heading">
      <div><h1>Результаты проверки</h1><div className="rv-meta"><span>{runId}</span>{run.data && <span>Документов в анализе: {run.data.doc_ids.length}</span>}{status && <span>{RUN_STATUS_LABELS[status]}</span>}</div></div>
      {status === 'done' && <div className="rv-heading-actions">{showList && next && <Link className="rv-btn rv-primary" to={locationFor(next.finding_id)}>{done ? 'Продолжить разбор' : 'Разобрать'} &nbsp; ›</Link>}
        {!useMocks && <nav className="rv-exports" aria-label="Скачать отчёт">
          <span>Скачать отчёт</span>
          {exportFormats.map(format => <a key={format} className="rv-btn" href={api.exportUrl(runId, format)} download>{format.toUpperCase()}</a>)}
        </nav>}</div>}
    </header>
    <p className="rv-disclaimer">Материал для проверки экспертом. Вердикт и приоритет рассчитаны по правилам. Окончательное решение принимает эксперт.</p>
    {status === 'failed' && <p role="alert">{analysisFailureText(run.data?.error)}</p>}
    {(!status || !['done', 'failed'].includes(status)) && <p role="status">Идёт анализ{run.data?.stage && ` · ${run.data.stage}`}</p>}
    {status === 'done' && (findings.isLoading ? <p role="status">Загружаем находки…</p> : <>
      {detail && !selected && <p role="alert">Запрошенная находка отсутствует в этой проверке.</p>}
      {showList ? <>
      <div className="rv-overview"><span>Решено {done} из {scope.length}</span>{progress}</div>
      <div className="rv-filterbar">
        <div className="rv-tabs" role="group" aria-label="Статус решения">{([['all','Все',scope.length],['open','Открытые',scope.length-done],['done','Решённые',done]] as const).map(([v,l,n]) =>
          <button type="button" key={v} aria-pressed={tab === v} onClick={() => change('status',v)}>{l} <span>{n}</span></button>)}</div>
        <input type="search" aria-label="Найти находку" placeholder="Найти находку" value={params.get('q') ?? ''} onChange={e => change('q',e.target.value)}/>
      </div>
      <details className="rv-morefilters"><summary>Фильтры{facets.some(([key]) => params.get(key)) ? ' · включены' : ''}</summary>
        <div>{facets.map(([key,label,options]) => <label key={key}>{label}<select value={params.get(key) ?? ''} onChange={e => change(key,e.target.value)}><option value="">Все</option>{Object.entries(options).map(([v,l]) => <option key={v} value={v}>{l}</option>)}</select></label>)}</div>
      </details>
      <FindingList findings={scopeFindings(list, params, byId)} documents={byId} detailUrl={locationFor}/>
      </> : <Suspense fallback={<p role="status">Загружаем сводку…</p>}>
        <RunDashboard summary={summarize(list, byId)} typeUrl={typeUrl} reviewUrl={reviewUrl}/>
      </Suspense>}
      {!useMocks && <ZipExportPanel key={`zip-${runId}`} runId={runId} />}
      {!useMocks && <DraftPanel key={runId} runId={runId} />}
    </>)}
  </section>
}

function DraftPanel({ runId }: { runId: string }) {
  const draft = useMutation({ mutationFn: () => api.createDraft(runId) })
  return (
    <section className="rv-draft" aria-label="Черновик редакции">
      <div className="rv-draft-intro">
        <button type="button" className="rv-btn" disabled={draft.isPending} onClick={() => draft.mutate()}>
          Собрать черновик редакции
        </button>
        <p>
          В копии документов войдут принятые и отредактированные правки.
        </p>
      </div>
      {draft.error && <p role="alert">Не удалось собрать черновик. {draft.error.message}</p>}
      {draft.data && draft.data.files.length === 0 && (
        <p role="status">Нет решений, которые можно внести в текст: примите или измените правку.</p>
      )}
      {draft.data && draft.data.files.length > 0 && (
        <ul className="rv-draft-files" role="status">
          {draft.data.files.map((file) => (
            <li key={file.doc_id}>
              <strong>{file.doc_id}</strong>
              <code>{file.path}</code>
              <code>{file.diff_path}</code>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
