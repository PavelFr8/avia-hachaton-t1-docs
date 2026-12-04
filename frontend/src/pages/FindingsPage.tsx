import { useQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import { RUN_STATUS_LABELS, SEVERITY_LABELS, TYPE_LABELS, VERDICT_LABELS } from '../api/labels'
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

  if (runs.isLoading) return <p>Загрузка…</p>
  if (!runId) return <p>Анализ ещё не запускали. Загрузите документы на вкладке «Документы».</p>

  const documentsById: Record<string, Document> = Object.fromEntries(
    (documents.data ?? []).map((document) => [document.doc_id, document]),
  )
  const list = findings.data ?? []
  const selected = list.find((f) => f.finding_id === params.get('finding')) ?? list[0]
  const status = run.data?.status

  return (
    <section className="findings">
      <header className="page-header">
        <div>
          <h1>Находки</h1>
          <p className="muted">
            {runId} · {status ? RUN_STATUS_LABELS[status] : '…'}
            {run.data && ` · документов: ${run.data.doc_ids.length}`}
            {findings.data && ` · находок: ${findings.data.length}`}
          </p>
        </div>
        {status === 'done' && (
          <a className="button secondary" href={api.exportUrl(runId)} download>
            Экспорт JSON
          </a>
        )}
      </header>
      {status === 'failed' && <p role="alert">Анализ упал: {run.data?.error}</p>}
      {status && status !== 'done' && status !== 'failed' && (
        <p role="status">Идёт анализ, этап: {run.data?.stage ?? '…'}</p>
      )}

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

      {status === 'done' && (
        <div className="findings__layout">
          <FindingList
            findings={list}
            documents={documentsById}
            selectedId={selected?.finding_id}
            onSelect={(findingId) => setParam('finding', findingId)}
          />
          {selected && <FindingCard finding={selected} documents={documentsById} />}
        </div>
      )}
    </section>
  )
}
