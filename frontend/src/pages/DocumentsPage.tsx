import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, useMocks } from '../api/client'
import { analysisFailureText, RUN_STATUS_LABELS } from '../api/labels'
import { DocumentMetadataForm } from '../components/DocumentMetadataForm'
import { useServerLlmMode } from './useServerLlmMode'
import { PageFrame } from '../components/PageFrame'
import { runDemo } from '../demo/demoSet'
import './WorkspacePages.css'

const supportedSuffixes = ['.txt', '.md', '.docx', '.pdf', '.xlsx']

const stageLabels = {
  parse: 'чтение файлов', extract: 'извлечение утверждений', pair: 'сопоставление',
  check: 'проверка условий', resolve: 'выбор варианта', explain: 'подготовка пояснений', export: 'формирование отчёта',
}
const documentTypeLabels = {
  normative: 'Норматив', standard: 'Стандарт', regulation: 'Регламент', instruction: 'Инструкция',
  notice: 'Уведомление', drawing: 'Чертёж', other: 'Другой',
}
const editionLabels = {
  active: 'Действует', superseded: 'Заменена', cancelled: 'Отменена', unknown: 'Не определён',
}

function FileIcon({ kind }: { kind: 'upload' | 'file' | 'close' }) {
  const paths = {
    upload: 'M12 16V4m-4 4 4-4 4 4M4 15v5h16v-5',
    file: 'M14 3H5v18h14V8zm0 0v5h5M8 12h8M8 16h6',
    close: 'm6 6 12 12M6 18 18 6',
  }
  const size = kind === 'upload' ? 32 : kind === 'file' ? 22 : 18
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[kind]} /></svg>
}

/** Чекбокс в шапке: все документы в анализе, ни одного или часть (полузакрашен). */
function SelectAllCheckbox({ selected, total, disabled, onChange }: {
  selected: number
  total: number
  disabled: boolean
  onChange: (selectAll: boolean) => void
}) {
  const checkbox = useRef<HTMLInputElement>(null)
  const allSelected = total > 0 && selected === total
  const someSelected = selected > 0 && !allSelected
  useEffect(() => {
    if (checkbox.current) checkbox.current.indeterminate = someSelected
  }, [someSelected])
  return <label className="erp-select-all" title={allSelected ? 'Снять выбор со всех' : 'Выбрать все'}>
    <input ref={checkbox} type="checkbox" className="corpus-ui-check"
      aria-label="Выбрать все документы"
      checked={allSelected} disabled={disabled || total === 0}
      onChange={() => onChange(!allSelected)}
    />
    <span className="erp-select-all-text" aria-hidden="true">Выбрать все</span>
  </label>
}

export function DocumentsPage() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [runId, setRunId] = useState<string>()
  const [previewId, setPreviewId] = useState<string>()
  const [detailsOpen, setDetailsOpen] = useState(false)
  const [selection, setSelection] = useState<string[] | null>(null)
  const [fileError, setFileError] = useState('')
  const [dragging, setDragging] = useState(false)
  const previewDialog = useRef<HTMLDialogElement>(null)
  const previewTrigger = useRef<HTMLButtonElement | null>(null)
  const server = useServerLlmMode()
  const documents = useQuery({ queryKey: ['documents'], queryFn: () => api.listDocuments() })
  const list = documents.data ?? []
  const selectedIds = list.filter(doc => selection === null || selection.includes(doc.doc_id)).map(doc => doc.doc_id)
  const previewDoc = list.find(doc => doc.doc_id === previewId)
  const text = useQuery({
    queryKey: ['document-text', previewId],
    queryFn: () => api.getDocumentText(previewId!),
    enabled: Boolean(previewDoc),
  })

  useEffect(() => {
    const dialog = previewDialog.current
    if (previewId && dialog && !dialog.open) {
      if (typeof dialog.showModal === 'function') dialog.showModal()
      else dialog.setAttribute('open', '')
    }
  }, [previewId])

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
    mutationFn: async () => api.startAnalysis({
      llm_mode: await server.loadMode(),
      ...(useMocks ? {} : { doc_ids: selectedIds }),
    }),
    onSuccess: (run) => {
      setRunId(run.run_id)
      queryClient.invalidateQueries({ queryKey: ['analyses'] })
    },
  })
  const demo = useMutation({
    mutationFn: async () => runDemo(await server.loadMode()),
    onSuccess: (run) => {
      setRunId(run.run_id)
      queryClient.invalidateQueries({ queryKey: ['analyses'] })
    },
    onSettled: refreshDocuments,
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
  const working = analyze.isPending || demo.isPending || (Boolean(runId) && status !== 'done' && status !== 'failed')
  const locked = working || upload.isPending || remove.isPending

  useEffect(() => {
    if (runId && status === 'done') {
      queryClient.invalidateQueries({ queryKey: ['analyses'] })
      queryClient.invalidateQueries({ queryKey: ['admin-metrics'] })
      navigate(`/findings?run=${encodeURIComponent(runId)}`)
    }
  }, [navigate, queryClient, runId, status])

  function closePreview() {
    previewDialog.current?.close?.()
    setPreviewId(undefined)
    previewTrigger.current?.focus()
  }

  function addFiles(files: File[]) {
    if (locked || !files.length) return
    if (files.some(file => !supportedSuffixes.some(suffix => file.name.toLowerCase().endsWith(suffix)))) {
      setFileError('Выберите файлы TXT, Markdown (.md), DOCX, PDF с текстовым слоем или XLSX.')
      return
    }
    setFileError('')
    upload.mutate(files)
  }

  const runButton = <button type="button" className="erp-btn erp-primary" disabled={selectedIds.length === 0 || locked} onClick={() => analyze.mutate()}>
    {working ? 'Анализ…' : useMocks ? 'Открыть пример анализа' : `Запустить анализ (${selectedIds.length})`}
  </button>
  const actions = <>
    {runButton}
    {!useMocks && <button type="button" className="erp-btn" disabled={locked} onClick={() => demo.mutate()}>Попробовать на примере</button>}
    {!useMocks && server.mode && <span className="erp-meta">LLM на сервере · {server.mode}</span>}
  </>

  return (
    <PageFrame title="Новая проверка" back={{ to: '/history', label: 'Мои проверки' }} actions={actions} className="corpus-ui-upload">
      <section className="erp-list" aria-label="Документы проверки">
        {!useMocks && (
          <div
            className={`corpus-ui-dropzone${dragging ? ' is-dragover' : ''}`}
            onDragOver={event => { event.preventDefault(); if (!locked) setDragging(true) }}
            onDragLeave={() => setDragging(false)}
            onDrop={event => { event.preventDefault(); setDragging(false); addFiles(Array.from(event.dataTransfer.files)) }}
          >
            <input className="corpus-ui-file-input" type="file" multiple accept={supportedSuffixes.join(',')} disabled={locked}
              aria-label="Выберите файлы набора" aria-describedby="upload-formats"
              onChange={event => {
                addFiles(Array.from(event.target.files ?? []))
                event.target.value = ''
              }}
            />
            <div className="corpus-ui-dropzone-content">
              <FileIcon kind="upload" />
              <strong>Перетащите документы сюда или</strong>
              <span className="erp-btn">Выбрать файлы…</span>
              <small id="upload-formats">TXT, Markdown (.md), DOCX, PDF с текстовым слоем, XLSX · Только открытые или маркированные учебные документы. Перед загрузкой удалите персональные данные и проверьте приложения.</small>
            </div>
          </div>
        )}
        {upload.isPending && <p className="corpus-ui-feedback" role="status">Загружаем файлы…</p>}
        {fileError && <p className="corpus-ui-feedback" role="alert">{fileError}</p>}
        {upload.error && !fileError && <p className="corpus-ui-feedback" role="alert">Ошибка загрузки. {upload.error.message}</p>}
        {documents.isPending && <p className="corpus-ui-feedback" role="status">Загружаем список документов…</p>}
        {documents.error && (
          <div className="corpus-ui-feedback" role="alert">
            <p>Не удалось загрузить список документов. {documents.error.message}</p>
            <button type="button" className="corpus-ui-link" onClick={() => documents.refetch()}>Повторить</button>
          </div>
        )}

        {list.length > 0 && (
          <div className="erp-grid-wrap"><table className="erp-grid erp-docs">
            <caption className="rv-sr">Добавленные документы</caption>
            <thead><tr>
              {!useMocks && <th className="erp-docs-check">
                <SelectAllCheckbox selected={selectedIds.length} total={list.length} disabled={locked}
                  onChange={selectAll => setSelection(selectAll ? null : [])} />
              </th>}
              <th>Файл</th><th>Обозначение</th><th>Тип</th><th>Уровень</th><th>Редакция</th><th>Дата</th><th>Формат</th>
              {!useMocks && <th className="erp-docs-remove"><span className="rv-sr">Убрать</span></th>}
            </tr></thead>
            <tbody>{list.map(doc => (
              <tr key={doc.doc_id}>
                {!useMocks && <td className="erp-docs-check">
                  <input type="checkbox" className="corpus-ui-check"
                    aria-label={`Включить в анализ ${doc.file_name}`}
                    checked={selectedIds.includes(doc.doc_id)} disabled={locked}
                    onChange={event => setSelection(event.target.checked
                      ? [...selectedIds, doc.doc_id]
                      : selectedIds.filter(id => id !== doc.doc_id))}
                  />
                </td>}
                <td className="erp-docs-name">
                  <button className="corpus-ui-filename"
                    aria-label={`Открыть текст ${doc.file_name}`}
                    aria-haspopup="dialog" type="button"
                    onClick={event => {
                      previewTrigger.current = event.currentTarget
                      // Сведения раскрыты сразу, если тип или уровень не распознаны.
                      setDetailsOpen(!doc.doc_type || doc.priority_level == null)
                      setPreviewId(doc.doc_id)
                    }}
                  >{doc.file_name}</button>
                </td>
                <td data-label="Обозначение">{doc.designation ?? '—'}</td>
                <td data-label="Тип">{doc.doc_type ? documentTypeLabels[doc.doc_type] : '—'}</td>
                <td data-label="Уровень">{doc.priority_level ?? '—'}</td>
                <td data-label="Редакция">{doc.edition ?? '—'}</td>
                <td data-label="Дата" className="erp-run-date">{doc.version_date ? doc.version_date.split('-').reverse().join('.') : '—'}</td>
                <td data-label="Формат">{doc.format.toUpperCase()}</td>
                {!useMocks && <td className="erp-docs-remove">
                  <button type="button" className="corpus-ui-icon-btn" disabled={locked}
                    title="Удалить из загруженных документов" onClick={() => remove.mutate(doc.doc_id)} aria-label={`Убрать ${doc.file_name}`}
                  ><FileIcon kind="close" /></button>
                </td>}
              </tr>
            ))}</tbody>
          </table></div>
        )}
        {list.length > 0 && <footer className="erp-statusbar"><span>Документов: {list.length}</span><span>В анализе: {selectedIds.length}</span></footer>}
      </section>
      {remove.error && <p className="corpus-ui-feedback" role="alert">Не удалось убрать документ. {remove.error.message}</p>}
      {status && <p className="corpus-ui-feedback" role="status">{runId} · {RUN_STATUS_LABELS[status]}{status === 'running' && run.data?.stage && ` · ${stageLabels[run.data.stage]}`}</p>}
      {analyze.error && <p className="corpus-ui-feedback" role="alert">Не удалось запустить анализ. {analyze.error.message}</p>}
      {demo.error && <p className="corpus-ui-feedback" role="alert">Не удалось запустить пример. {demo.error.message}</p>}
      {run.error && (
        <div className="corpus-ui-feedback" role="alert">
          <p>Не удалось получить статус {runId}. {run.error.message}</p>
          <button type="button" className="corpus-ui-link" onClick={() => run.refetch()}>Проверить статус</button>
        </div>
      )}
      {status === 'failed' && <p className="corpus-ui-feedback" role="alert">{analysisFailureText(run.data?.error)}</p>}

      {previewDoc && (
        <dialog ref={previewDialog} className="corpus-ui-document-dialog" aria-labelledby="document-preview-title"
          onCancel={event => { event.preventDefault(); closePreview() }}
          onClick={event => { if (event.target === event.currentTarget) closePreview() }}
        >
          <header className="corpus-ui-dialog-head">
            <div><h2 id="document-preview-title">{previewDoc.file_name}</h2><p>{previewDoc.designation ?? previewDoc.doc_id}</p></div>
            <button className="corpus-ui-icon-btn" type="button" aria-label="Закрыть текст" onClick={closePreview}><FileIcon kind="close" /></button>
          </header>
          <div className="corpus-ui-paper">
            <details open={detailsOpen} onToggle={event => setDetailsOpen(event.currentTarget.open)}>
              <summary>Сведения о документе</summary>
              <dl className="corpus-ui-details">
                <dt>ID</dt><dd>{previewDoc.doc_id}</dd>
                <dt>Тип</dt><dd>{previewDoc.doc_type ? documentTypeLabels[previewDoc.doc_type] : '—'}</dd>
                <dt>Уровень иерархии</dt><dd>{previewDoc.priority_level ?? '—'}</dd>
                <dt>Статус редакции</dt><dd>{editionLabels[previewDoc.status]}</dd>
                <dt>SHA-256</dt><dd>{previewDoc.sha256}</dd>
              </dl>
              {!useMocks && <DocumentMetadataForm key={previewDoc.doc_id} document={previewDoc} typeLabels={documentTypeLabels} />}
            </details>
            {text.isPending && <p role="status">Загружаем исходный текст…</p>}
            {text.error && (
              <div role="alert">
                <p>Не удалось открыть текст. {text.error.message}</p>
                <button className="corpus-ui-link" type="button" onClick={() => text.refetch()}>Повторить</button>
              </div>
            )}
            {text.data && <pre>{text.data.source_text || 'Документ пуст.'}</pre>}
          </div>
        </dialog>
      )}
    </PageFrame>
  )
}
