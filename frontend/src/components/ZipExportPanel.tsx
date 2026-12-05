import { useState } from 'react'
import { api, type ZipPart } from '../api/client'

const ZIP_PARTS: { part: ZipPart; label: string; hint: string }[] = [
  { part: 'json', label: 'Отчёт JSON', hint: 'схема ТЗ' },
  { part: 'html', label: 'Отчёт HTML', hint: 'открыть в браузере' },
  { part: 'docx', label: 'Отчёт DOCX', hint: 'для Word' },
  { part: 'drafts', label: 'Согласованные копии', hint: 'документы с принятыми правками' },
  { part: 'diffs', label: 'Изменения (diff)', hint: 'что поменялось в каждой копии' },
]

/** Архив ZIP: эксперт отмечает, какие файлы положить в него. */
export function ZipExportPanel({ runId }: { runId: string }) {
  const [chosen, setChosen] = useState<Set<ZipPart>>(new Set(['json', 'drafts']))
  const parts = ZIP_PARTS.map(item => item.part).filter(part => chosen.has(part))
  const toggle = (part: ZipPart) => setChosen(current => {
    const next = new Set(current)
    if (next.has(part)) next.delete(part)
    else next.add(part)
    return next
  })
  return <section className="rv-zip" aria-label="Архив ZIP">
    <fieldset>
      <legend>Что положить в архив</legend>
      {ZIP_PARTS.map(({ part, label, hint }) => <label key={part}>
        <input type="checkbox" checked={chosen.has(part)} onChange={() => toggle(part)}/>
        <span>{label}</span><small>{hint}</small>
      </label>)}
    </fieldset>
    <div className="rv-zip-actions">
      {parts.length
        ? <a className="rv-btn rv-primary" href={api.zipUrl(runId, parts)} download>Скачать ZIP</a>
        : <button type="button" className="rv-btn rv-primary" disabled>Скачать ZIP</button>}
      <p>{parts.length ? 'Копии и diff попадут в архив только по документам с принятыми правками.' : 'Отметьте хотя бы один файл.'}</p>
    </div>
  </section>
}
