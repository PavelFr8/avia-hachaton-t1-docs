import { useMutation, useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { api, type ExportFormat, useMocks } from '../api/client'
import { analysisFailureText, RUN_STATUS_LABELS, SEVERITY_LABELS, TYPE_LABELS, VERDICT_LABELS } from '../api/labels'
import type { AnalysisRun, Document, FindingFilters } from '../api/types'
import { FindingCard } from '../components/FindingCard'
import { FindingList } from '../components/FindingList'

function latestRun(runs: AnalysisRun[]): AnalysisRun | undefined {
  return [...runs].sort((a, b) => b.run_id.localeCompare(a.run_id))[0]
}

function Select<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string
  value: T | undefined
  options: Record<T, string>
  onChange: (value: T | undefined) => void
}) {
  return (
    <label className="filter">
      <span>{label}</span>
      <select
        value={value ?? ''}
        onChange={(event) => onChange((event.target.value || undefined) as T | undefined)}
      >
        <option value="">все</option>
        {(Object.keys(options) as T[]).map((key) => (
          <option key={key} value={key}>
            {options[key]}
          </option>
        ))}
      </select>
    </label>
  )
}

const EXPORT_FORMATS: ExportFormat[] = ['json', 'html', 'docx']

export function FindingsPage() {
  const [params, setParams] = useSearchParams()
  const runs = useQuery({ queryKey: ['analyses'], queryFn: api.listAnalyses })
  const documents = useQuery({ queryKey: ['documents'], queryFn: api.listDocuments })
  const runId = params.get('run') ?? latestRun(runs.data ?? [])?.run_id
  const run = useQuery({
    queryKey: ['analysis', runId],
    queryFn: () => api.getAnalysis(runId as string),
    enabled: Boolean(runId),
    refetchInterval: (query) =>
      query.state.data && ['done', 'failed'].includes(query.state.data.status) ? false : 1000,
  })
  const filters: FindingFilters = {
    verdict: (params.get('verdict') ?? undefined) as FindingFilters['verdict'],
    type: (params.get('type') ?? undefined) as FindingFilters['type'],
    severity: (params.get('severity') ?? undefined) as FindingFilters['severity'],
  }
  const findings = useQuery({
    queryKey: ['findings', runId, filters],
    queryFn: () => api.listFindings(runId as string, filters),
    enabled: run.data?.status === 'done',
  })

  const setParam = (key: string, value: string | undefined) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    if (key !== 'finding') next.delete('finding')
    setParams(next)
  }

  const error = runs.error ?? run.error ?? documents.error ?? findings.error
  if (error) return <p role="alert">Не удалось загрузить данные. {error.message}</p>
  if (runs.isLoading) return <p role="status">Загружаем результаты…</p>
  if (!runId) return (
    <section className="review-empty">
      <h1>Проверка документов</h1>
      <p>Загрузите документы и запустите первый анализ.</p>
      <Link className="button" to="/documents">Загрузить документы</Link>
    </section>
  )

  const documentsById: Record<string, Document> = Object.fromEntries(
    (documents.data ?? []).map((document) => [document.doc_id, document]),
  )
  const list = findings.data ?? []
  const selected = list.find((f) => f.finding_id === params.get('finding')) ?? list[0]
  const status = run.data?.status

  return (
    <section className="findings">
      <header className="page-header review-header">
        <div>
          <h1>Проверка документов</h1>
          <p className="review-context">
            {run.data && <span>Документов в анализе: {run.data.doc_ids.length}</span>}
            {status && <span className="run-status">{RUN_STATUS_LABELS[status]}</span>}
          </p>
        </div>
        <div className="run-tools">
          {(runs.data?.length ?? 0) > 1 ? (
            <label className="run-picker">Запуск
              <select value={runId} onChange={(e) => setParam('run', e.target.value)}>
                {runs.data?.map((item) => <option key={item.run_id}>{item.run_id}</option>)}
              </select>
            </label>
          ) : <span className="mono">{runId}</span>}
          {status === 'done' && !useMocks && (
            <nav className="export-links" aria-label="Скачать отчёт">
              {EXPORT_FORMATS.map((format) => (
                <a key={format} className="button secondary" href={api.exportUrl(runId, format)} download>
                  {format.toUpperCase()}
                </a>
              ))}
            </nav>
          )}
        </div>
      </header>
      <p className="disclaimer">
        Материал для проверки экспертом, а не официальное заключение. Вердикт и правило вычислены кодом,
        окончательное решение — за экспертом.
      </p>
      {status === 'done' && !useMocks && <DraftPanel runId={runId} />}
      {status === 'failed' && <p role="alert">{analysisFailureText(run.data?.error)}</p>}
      {(!status || !['done', 'failed'].includes(status)) && (
        <p role="status">Идёт анализ{run.data?.stage && ` · ${run.data.stage}`}</p>
      )}

      {status === 'done' && (
        <div className="findings__layout">
          <aside className="review-queue" aria-label="Список находок">
            <div className="queue-heading"><h2>Находки</h2>{findings.data && <span>{list.length}</span>}</div>
            <details className="queue-filters">
              <summary>Фильтры{Object.values(filters).some(Boolean) ? ' · включены' : ''}</summary>
              <div className="filters">
                <Select
                  label="Вердикт"
                  value={filters.verdict}
                  options={VERDICT_LABELS}
                  onChange={(value) => setParam('verdict', value)}
                />
                <Select
                  label="Тип"
                  value={filters.type}
                  options={TYPE_LABELS}
                  onChange={(value) => setParam('type', value)}
                />
                <Select
                  label="Критичность"
                  value={filters.severity ?? undefined}
                  options={SEVERITY_LABELS}
                  onChange={(value) => setParam('severity', value)}
                />
              </div>
            </details>
            {findings.isLoading ? <p role="status">Загружаем находки…</p> : (
              <FindingList
                findings={list}
                documents={documentsById}
                selectedId={selected?.finding_id}
                onSelect={(findingId) => setParam('finding', findingId)}
              />
            )}
          </aside>
          {selected && <FindingCard key={runId + selected.finding_id} finding={selected} documents={documentsById} />}
        </div>
      )}
    </section>
  )
}

function DraftPanel({ runId }: { runId: string }) {
  const draft = useMutation({ mutationFn: () => api.createDraft(runId) })
  return (
    <section className="draft-panel" aria-label="Черновик редакции">
      <div className="draft-panel__intro">
        <button type="button" className="secondary" disabled={draft.isPending} onClick={() => draft.mutate()}>
          Собрать черновик редакции
        </button>
        <p className="muted">
          Принятые и изменённые правки вносятся в копии документов; исходные файлы не меняются.
        </p>
      </div>
      {draft.error && <p role="alert">Не удалось собрать черновик. {draft.error.message}</p>}
      {draft.data && draft.data.files.length === 0 && (
        <p role="status">Нет решений, которые можно внести в текст: примите или измените правку.</p>
      )}
      {draft.data && draft.data.files.length > 0 && (
        <ul className="draft-panel__files" role="status">
          {draft.data.files.map((file) => (
            <li key={file.doc_id}>
              <span className="mono">{file.doc_id}</span>
              <code>{file.path}</code>
              <code className="muted">{file.diff_path}</code>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
