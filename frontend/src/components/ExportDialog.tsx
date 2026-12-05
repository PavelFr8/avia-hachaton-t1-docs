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

/** Окно выгрузки: один формат отчёта, как «Сохранить как», и части архива галочками. */
export function ExportDialog({ runId, hasDecisions, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const [report, setReport] = useState<ExportFormat>('html')
  const [parts, setParts] = useState<Set<ArchivePart>>(new Set(hasDecisions ? ['drafts', 'diffs'] : []))
  useEffect(() => {
    const node = dialog.current
    if (!node) return
    const opener = document.activeElement as HTMLElement | null
    if (node.showModal) node.showModal()
    else node.setAttribute('open', '')
    return () => { if (node.close) node.close(); opener?.focus() }
  }, [])
  const toggle = (part: ArchivePart) => setParts(current => {
    const next = new Set(current)
    if (next.has(part)) next.delete(part)
    else next.add(part)
    return next
  })
  const include = ARCHIVE_PARTS.map(item => item.part).filter(part => parts.has(part))
  return <dialog ref={dialog} className="rv-dialog rv-export" aria-labelledby={titleId} onCancel={onClose}
    onClick={event => { if (event.target === event.currentTarget) onClose() }}>
    <header><div><h2 id={titleId}>Выгрузка отчёта</h2><p>Архив с папкой проверки: отчёт и выбранные файлы.</p></div></header>
    <fieldset>
      <legend>Формат отчёта</legend>
      {REPORT_FORMATS.map(({ format, label, hint }) => <label key={format} className="rv-export-option">
        <input type="radio" name="report-format" checked={report === format} onChange={() => setReport(format)}/>
        <span>{label}</span><small>{hint}</small>
      </label>)}
      <p className="rv-export-note">Нужен ещё один формат — выгрузите архив повторно.</p>
    </fieldset>
    <fieldset>
      <legend>Добавить в архив</legend>
      {ARCHIVE_PARTS.map(({ part, label, hint }) => <label key={part} className="rv-export-option">
        <input type="checkbox" checked={parts.has(part)} disabled={!hasDecisions} onChange={() => toggle(part)}/>
        <span>{label}</span><small>{hint}</small>
      </label>)}
      {!hasDecisions && <p className="rv-export-note">Появятся после решений по находкам.</p>}
    </fieldset>
    <footer>
      <button type="button" className="rv-btn" onClick={onClose}>Отмена</button>
      <a className="rv-btn rv-primary" href={api.exportArchiveUrl(runId, report, include)} download onClick={onClose}>Скачать архив</a>
    </footer>
  </dialog>
}
