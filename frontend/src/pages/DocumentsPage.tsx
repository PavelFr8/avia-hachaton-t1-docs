import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { RUN_STATUS_LABELS } from '../api/labels'

export function DocumentsPage() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [runId, setRunId] = useState<string>()
  const health = useQuery({ queryKey: ['health'], queryFn: api.getHealth })
  const documents = useQuery({ queryKey: ['documents'], queryFn: api.listDocuments })
  const refreshDocuments = () => queryClient.invalidateQueries({ queryKey: ['documents'] })
  const upload = useMutation({ mutationFn: api.uploadDocuments, onSuccess: refreshDocuments })
  const remove = useMutation({ mutationFn: api.deleteDocument, onSuccess: refreshDocuments })
  const analyze = useMutation({
    mutationFn: () => api.startAnalysis({ llm_mode: health.data?.llm_mode ?? 'off' }),
    onSuccess: (run) => {
      setRunId(run.run_id)
      queryClient.invalidateQueries({ queryKey: ['analyses'] })
    },
  })
  const run = useQuery({
    queryKey: ['analysis', runId],
    queryFn: () => api.getAnalysis(runId as string),
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status === 'done' || status === 'failed' ? false : 1000
    },
  })
  const status = run.data?.status

  useEffect(() => {
    if (runId && status === 'done') navigate(`/findings?run=${runId}`)
  }, [navigate, runId, status])

  const list = documents.data ?? []
  const busy = analyze.isPending || (Boolean(runId) && status !== 'done' && status !== 'failed')

  return (
    <section className="documents">
      <header className="page-header">
        <div>
          <h1>Документы</h1>
          <p className="muted">
            TXT в UTF-8. Исходные файлы не меняются: сервис хранит копии и только предлагает правки.
          </p>
        </div>
      </header>

      <label className="dropzone">
        <span>Выберите файлы набора</span>
        <input
          type="file"
          multiple
          accept=".txt"
          onChange={(event) => {
            upload.mutate(Array.from(event.target.files ?? []))
            event.target.value = ''
          }}
        />
      </label>
      {upload.error && <p role="alert">{upload.error.message}</p>}

      <table className="table">
        <thead>
          <tr>
            <th>ID</th>
            <th>Файл</th>
            <th>Обозначение</th>
            <th>Тип</th>
            <th>Редакция</th>
            <th>sha256</th>
            <th aria-label="Действия" />
          </tr>
        </thead>
        <tbody>
          {list.map((document) => (
            <tr key={document.doc_id}>
              <td>{document.doc_id}</td>
              <td>{document.file_name}</td>
              <td>{document.designation ?? '—'}</td>
              <td>
                {document.doc_type ?? '—'}
                {document.priority_level != null && ` · ур. ${document.priority_level}`}
              </td>
              <td>
                {document.edition ?? '—'}
                {document.version_date && ` · ${document.version_date}`}
              </td>
              <td className="mono">{document.sha256.slice(0, 12)}</td>
              <td>
                <button
                  type="button"
                  className="link"
                  onClick={() => remove.mutate(document.doc_id)}
                  aria-label={`Убрать ${document.file_name}`}
                >
                  Убрать
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {list.length === 0 && <p className="muted">Документов пока нет.</p>}

      <div className="actions">
        <button type="button" disabled={list.length === 0 || busy} onClick={() => analyze.mutate()}>
          {busy ? 'Анализ…' : `Запустить анализ (${list.length})`}
        </button>
        <span className="muted">LLM: {health.data?.llm_mode ?? '…'}</span>
        {status && (
          <span role="status">
            {runId} · {RUN_STATUS_LABELS[status]}
            {run.data?.stage && status !== 'done' && ` · ${run.data.stage}`}
          </span>
        )}
      </div>
      {analyze.error && <p role="alert">{analyze.error.message}</p>}
      {status === 'failed' && <p role="alert">Анализ упал: {run.data?.error}</p>}
    </section>
  )
}
