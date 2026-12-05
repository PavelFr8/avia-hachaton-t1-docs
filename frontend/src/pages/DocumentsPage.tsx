import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, useMocks } from '../api/client'
import { analysisFailureText, RUN_STATUS_LABELS } from '../api/labels'

export function DocumentsPage() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [runId, setRunId] = useState<string>()
  const [previewId, setPreviewId] = useState<string>()
  const [selection, setSelection] = useState<string[] | null>(null)
  const previewHeading = useRef<HTMLHeadingElement>(null)
  const previewTrigger = useRef<HTMLButtonElement | null>(null)
  const health = useQuery({ queryKey: ['health'], queryFn: api.getHealth })
  const documents = useQuery({ queryKey: ['documents'], queryFn: api.listDocuments })
  const list = documents.data ?? []
  const selectedIds = list.filter(doc => selection === null || selection.includes(doc.doc_id)).map(doc => doc.doc_id)
  const previewDoc = list.find(doc => doc.doc_id === previewId)
  const text = useQuery({
    queryKey: ['document-text', previewId],
    queryFn: () => api.getDocumentText(previewId!),
    enabled: Boolean(previewDoc),
  })

  useEffect(() => { previewHeading.current?.focus() }, [previewId])

  const refreshDocuments = () => queryClient.invalidateQueries({ queryKey: ['documents'] })
  const upload = useMutation({
    mutationFn: api.uploadDocuments,
    onSuccess: (uploaded) => {
      setSelection(current => [...new Set([...(current ?? []), ...uploaded.map(doc => doc.doc_id)])])
    },
    onSettled: refreshDocuments,
  })
  const remove = useMutation({
    mutationFn: api.deleteDocument,
    onSuccess: (_, docId) => {
      if (docId === previewId) setPreviewId(undefined)
      setSelection(current => current?.filter(id => id !== docId) ?? null)
      queryClient.removeQueries({ queryKey: ['document-text', docId] })
      return refreshDocuments()
    },
  })
  const analyze = useMutation({
    mutationFn: () => api.startAnalysis({
      llm_mode: health.data?.llm_mode ?? 'off',
      ...(useMocks ? {} : { doc_ids: selectedIds }),
    }),
    onSuccess: (run) => {
      setRunId(run.run_id)
      queryClient.invalidateQueries({ queryKey: ['analyses'] })
    },
  })
  const run = useQuery({
    queryKey: ['analysis', runId],
    queryFn: () => api.getAnalysis(runId!),
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return query.state.status === 'error' || status === 'done' || status === 'failed' ? false : 1000
    },
  })
  const status = run.data?.status
  const working = analyze.isPending || (Boolean(runId) && status !== 'done' && status !== 'failed')
  const locked = working || upload.isPending || remove.isPending

  useEffect(() => {
    if (runId && status === 'done') navigate(`/findings?run=${encodeURIComponent(runId)}`)
  }, [navigate, runId, status])

  function closePreview() {
    setPreviewId(undefined)
    previewTrigger.current?.focus()
  }

  return (
    <section className="documents">
      <header className="page-header">
        <h1>Документы</h1>
      </header>

      {!useMocks && (
        <label className="dropzone">
          <span>Выберите файлы набора</span>
          <input
            type="file"
            multiple
            accept=".txt,.docx,.pdf,.xlsx"
            aria-describedby="upload-formats"
            disabled={locked}
            onChange={(event) => {
              const files = Array.from(event.target.files ?? [])
              if (files.length > 0) upload.mutate(files)
              event.target.value = ''
            }}
          />
        </label>
      )}
      {!useMocks && (
        <p id="upload-formats" className="muted">Форматы: TXT, DOCX, PDF с текстовым слоем, XLSX.</p>
      )}
      {upload.isPending && <p role="status">Загружаем файлы…</p>}
      {upload.error && <p role="alert">Ошибка загрузки. {upload.error.message}</p>}
      {documents.isPending && <p role="status">Загружаем список документов…</p>}
      {documents.error && (
        <div role="alert">
          <p>Не удалось загрузить список документов. {documents.error.message}</p>
          <button type="button" className="link" onClick={() => documents.refetch()}>Повторить</button>
        </div>
      )}

      {list.length > 0 && (
        <table className="table">
          <thead>
            <tr>
              {!useMocks && <th>В анализ</th>}
              <th>Файл</th>
              <th>Обозначение</th>
              <th>Редакция</th>
              <th>Дата редакции</th>
              {!useMocks && <th aria-label="Действия" />}
            </tr>
          </thead>
          <tbody>
            {list.map(doc => (
              <tr key={doc.doc_id}>
                {!useMocks && (
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`Включить в анализ ${doc.file_name}`}
                      checked={selectedIds.includes(doc.doc_id)}
                      disabled={locked}
                      onChange={(event) => setSelection(event.target.checked
                        ? [...selectedIds, doc.doc_id]
                        : selectedIds.filter(id => id !== doc.doc_id))}
                    />
                  </td>
                )}
                <td>
                  <button
                    className="link"
                    aria-label={`Открыть текст ${doc.file_name}`}
                    aria-expanded={doc.doc_id === previewId}
                    type="button"
                    onClick={(event) => {
                      previewTrigger.current = event.currentTarget
                      setPreviewId(doc.doc_id)
                    }}
                  >
                    {doc.file_name}
                  </button>
                </td>
                <td>{doc.designation ?? '—'}</td>
                <td>{doc.edition ?? '—'}</td>
                <td>{doc.version_date ?? '—'}</td>
                {!useMocks && (
                  <td>
                    <button
                      type="button"
                      className="link"
                      disabled={locked}
                      onClick={() => remove.mutate(doc.doc_id)}
                      aria-label={`Убрать ${doc.file_name}`}
                    >
                      Убрать
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {documents.isSuccess && list.length === 0 && <p className="muted">Документов пока нет.</p>}
      {remove.error && <p role="alert">Не удалось убрать документ. {remove.error.message}</p>}

      {previewDoc && (
        <section aria-labelledby="document-preview-title">
          <header className="page-header">
            <h2 id="document-preview-title" ref={previewHeading} tabIndex={-1}>{previewDoc.file_name}</h2>
            <button type="button" className="secondary" onClick={closePreview}>Закрыть текст</button>
          </header>
          <details>
            <summary>Сведения о документе</summary>
            <dl>
              <dt>ID</dt><dd>{previewDoc.doc_id}</dd>
              <dt>Тип</dt><dd>{previewDoc.doc_type ?? '—'}</dd>
              <dt>Уровень иерархии</dt><dd>{previewDoc.priority_level ?? '—'}</dd>
              <dt>Статус редакции</dt><dd>{previewDoc.status}</dd>
              <dt>SHA-256</dt><dd className="mono" style={{ overflowWrap: 'anywhere' }}>{previewDoc.sha256}</dd>
            </dl>
          </details>
          {text.isPending && <p role="status">Загружаем исходный текст…</p>}
          {text.error && (
            <div role="alert">
              <p>Не удалось открыть текст. {text.error.message}</p>
              <button type="button" className="link" onClick={() => text.refetch()}>Повторить</button>
            </div>
          )}
          {text.data && (
            text.data.source_text
              ? <pre className="mono" style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{text.data.source_text}</pre>
              : <p className="muted">Документ пуст.</p>
          )}
        </section>
      )}

      <div className="actions">
        <button type="button" disabled={selectedIds.length === 0 || locked} onClick={() => analyze.mutate()}>
          {working ? 'Анализ…' : useMocks ? 'Открыть пример анализа' : `Запустить анализ (${selectedIds.length})`}
        </button>
        {!useMocks && health.data && <span className="muted">LLM · {health.data.llm_mode}</span>}
        {status && <span role="status">{runId} · {RUN_STATUS_LABELS[status]}{run.data?.stage && status !== 'done' && ` · ${run.data.stage}`}</span>}
      </div>
      {analyze.error && <p role="alert">Не удалось запустить анализ. {analyze.error.message}</p>}
      {run.error && (
        <div role="alert">
          <p>Не удалось получить статус {runId}. {run.error.message}</p>
          <button type="button" className="link" onClick={() => run.refetch()}>Проверить статус</button>
        </div>
      )}
      {status === 'failed' && <p role="alert">{analysisFailureText(run.data?.error)}</p>}
    </section>
  )
}
