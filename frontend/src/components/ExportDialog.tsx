import { useQuery } from '@tanstack/react-query'
import { useEffect, useId, useRef, useState } from 'react'
import { api, type ArchivePart, type ExportFormat } from '../api/client'

const REPORT_FORMATS: { format: ExportFormat; label: string; hint: string }[] = [
  { format: 'html', label: 'HTML', hint: 'открыть в браузере' },
  { format: 'docx', label: 'DOCX', hint: 'для Word' },
  { format: 'json', label: 'JSON', hint: 'схема ТЗ, для систем заказчика' },
]

const ARCHIVE_PARTS: { part: ArchivePart; label: string; hint: string }[] = [
  { part: 'drafts', label: 'Согласованные копии документов', hint: 'тексты с принятыми правками' },
  { part: 'diffs', label: 'Изменения (diff)', hint: 'что поменялось в каждой копии' },
]

type Props = { runId: string; hasDecisions: boolean; onClose: () => void }

function toggled<T>(current: Set<T>, item: T): Set<T> {
  const next = new Set(current)
  if (next.has(item)) next.delete(item)
  else next.add(item)
  return next
}

/** Документы проверки, часть текста которых получена OCR: для них копии с правками не будет. */
function useScannedFiles(runId: string): string[] {
  const run = useQuery({ queryKey: ['analysis', runId], queryFn: () => api.getAnalysis(runId) })
  const documents = useQuery({ queryKey: ['documents'], queryFn: api.listDocuments })
  const inRun = new Set(run.data?.doc_ids ?? [])
  return (documents.data ?? [])
    .filter(doc => inRun.has(doc.doc_id) && doc.ocr_pages?.length)
    .map(doc => doc.file_name)
}

/** Окно выгрузки: форматы отчёта и части архива галочками; каждый формат — своя папка в архиве. */
export function ExportDialog({ runId, hasDecisions, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const [reports, setReports] = useState<Set<ExportFormat>>(new Set(['html']))
  const [parts, setParts] = useState<Set<ArchivePart>>(new Set(hasDecisions ? ['drafts', 'diffs'] : []))
  const scannedFiles = useScannedFiles(runId)
  useEffect(() => {
    const node = dialog.current
    if (!node) return
    const opener = document.activeElement as HTMLElement | null
    if (node.showModal) node.showModal()
    else node.setAttribute('open', '')
    return () => { if (node.close) node.close(); opener?.focus() }
  }, [])
  const chosenReports = REPORT_FORMATS.map(item => item.format).filter(format => reports.has(format))
  const include = ARCHIVE_PARTS.map(item => item.part).filter(part => parts.has(part))
  return <dialog ref={dialog} className="rv-dialog rv-export" aria-labelledby={titleId} onCancel={onClose}
    onClick={event => { if (event.target === event.currentTarget) onClose() }}>
    <header><div><h2 id={titleId}>Выгрузка отчёта</h2><p>Архив с папкой проверки: каждый формат отчёта — в своей папке.</p></div></header>
    <fieldset>
      <legend>Формат отчёта</legend>
      {REPORT_FORMATS.map(({ format, label, hint }) => <label key={format} className="rv-export-option">
        <input type="checkbox" checked={reports.has(format)} onChange={() => setReports(current => toggled(current, format))}/>
        <span>{label}</span><small>{hint}</small>
      </label>)}
      {chosenReports.length === 0 && <p className="rv-export-note" role="alert">Выберите хотя бы один формат.</p>}
    </fieldset>
    <fieldset>
      <legend>Добавить в архив</legend>
      {ARCHIVE_PARTS.map(({ part, label, hint }) => <label key={part} className="rv-export-option">
        <input type="checkbox" checked={parts.has(part)} disabled={!hasDecisions} onChange={() => setParts(current => toggled(current, part))}/>
        <span>{label}</span><small>{hint}</small>
      </label>)}
      {!hasDecisions && <p className="rv-export-note">Появятся после решений по находкам.</p>}
      {scannedFiles.length > 0 && <p className="rv-export-note rv-export-scan">
        Текст документов {scannedFiles.join(', ')} распознан OCR: копию с правками для них не собираем, в архиве будут только отчёт и diff.
      </p>}
    </fieldset>
    <footer>
      <button type="button" className="rv-btn" onClick={onClose}>Отмена</button>
      {chosenReports.length > 0
        ? <a className="rv-btn rv-primary" href={api.exportArchiveUrl(runId, chosenReports, include)} download onClick={onClose}>Скачать архив</a>
        : <button type="button" className="rv-btn rv-primary" disabled>Скачать архив</button>}
    </footer>
  </dialog>
}
