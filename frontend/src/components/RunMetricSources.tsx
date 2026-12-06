import { useQuery } from '@tanstack/react-query'
import { useId, useState } from 'react'
import { api } from '../api/client'
import type { Document } from '../api/types'
import './RunMetricSources.css'

export function RunDocumentText({ runId, docId }: { runId: string; docId: string }) {
  const text = useQuery({
    queryKey: ['run-document-text', runId, docId],
    queryFn: () => api.getDocumentText(docId, runId),
  })
  return <>
    {text.isPending && <p role="status">Загружаем текст…</p>}
    {text.isError && <p role="alert">Текст из проверки недоступен. {text.error.message}{' '}
      <button type="button" className="corpus-ui-link" onClick={() => text.refetch()}>Повторить</button>
    </p>}
    {text.isSuccess && (text.data.source_text
      ? <pre className="source-snapshot-text" aria-label={'Текст из проверки ' + runId} tabIndex={0}>{text.data.source_text}</pre>
      : <p>В снимке нет извлечённого текста.</p>)}
  </>
}

function SnapshotText({ runId, file }: { runId: string; file: Document }) {
  return <>
    <p className="source-fingerprint">SHA-256 загруженного файла <code>{file.sha256}</code></p>
    {!!file.warnings?.length && <details>
      <summary>Замечания при чтении файла ({file.warnings.length})</summary>
      <ul>{file.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>
    </details>}
    <RunDocumentText runId={runId} docId={file.doc_id}/>
  </>
}

function DocumentList({ runId }: { runId: string }) {
  const documents = useQuery({ queryKey: ['run-documents', runId], queryFn: () => api.listDocuments(runId) })
  const [selected, setSelected] = useState<string>()
  const listId = useId()
  if (documents.isPending) return <p role="status">Загружаем документы проверки…</p>
  if (documents.isError) return <p role="alert">Не удалось загрузить список документов. {documents.error.message}{' '}
    <button type="button" className="corpus-ui-link" onClick={() => documents.refetch()}>Повторить</button>
  </p>
  if (!documents.data.length) return <p>В снимке проверки нет документов.</p>
  return <ul>{documents.data.map(file => {
    const expanded = selected === file.doc_id
    const panelId = listId + '-' + file.doc_id
    return <li key={file.doc_id}>
      <div className="source-file-row"><span>{file.file_name}{file.created_for_testing && <small>Учебный файл</small>}</span>
        <button type="button" className="corpus-ui-link" aria-expanded={expanded} aria-controls={panelId}
          aria-label={(expanded ? 'Скрыть текст: ' : 'Открыть текст из проверки: ') + file.file_name}
          onClick={() => setSelected(expanded ? undefined : file.doc_id)}>
          {expanded ? 'Скрыть текст' : 'Открыть текст из проверки'}
        </button>
      </div>
      <div id={panelId} hidden={!expanded}>{expanded && <SnapshotText runId={runId} file={file}/>}</div>
    </li>
  })}</ul>
}

export function RunMetricSources({ runId }: { runId: string }) {
  const [open, setOpen] = useState(false)
  return <details className="quality-details metric-sources" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Исходные документы</summary>
    {open && <DocumentList key={runId} runId={runId}/>}
  </details>
}
