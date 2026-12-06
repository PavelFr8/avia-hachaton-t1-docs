import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { api } from '../api/client'
import type { DocType, Document } from '../api/types'

/** Уровни иерархии по умолчанию — как в backend/config/hierarchy.yaml. */
const DEFAULT_LEVELS: Partial<Record<DocType, number>> = {
  normative: 1, standard: 2, regulation: 3, instruction: 4,
}

/**
 * Ручное указание типа, уровня и обозначения документа.
 * Нужно, когда шапку не удалось распознать (например, «АВИАЦИОННЫЕ ПРАВИЛА. Часть 25»):
 * без уровня правило иерархии не может выбрать документ, и находка уходит эксперту.
 */
export function DocumentMetadataForm({ document, typeLabels }: {
  document: Document
  typeLabels: Record<DocType, string>
}) {
  const queryClient = useQueryClient()
  const [docType, setDocType] = useState<DocType | ''>(document.doc_type ?? '')
  const [level, setLevel] = useState(document.priority_level?.toString() ?? '')
  const [designation, setDesignation] = useState(document.designation ?? '')
  const save = useMutation({
    mutationFn: () => api.updateDocument(document.doc_id, {
      doc_type: docType || null,
      priority_level: level ? Number(level) : null,
      designation: designation.trim() || null,
    }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['documents'] }),
  })

  function chooseType(value: DocType | '') {
    setDocType(value)
    const preset = value ? DEFAULT_LEVELS[value] : undefined
    setLevel(preset?.toString() ?? '')
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    save.mutate()
  }

  return (
    <form className="corpus-ui-meta-form" onSubmit={submit} aria-label="Сведения для иерархии">
      <label>Тип
        <select value={docType} onChange={event => chooseType(event.target.value as DocType | '')}>
          <option value="">Не указан</option>
          {(Object.keys(typeLabels) as DocType[]).map(type => <option key={type} value={type}>{typeLabels[type]}</option>)}
        </select>
      </label>
      <label>Уровень
        <input type="number" min={1} max={9} step={1} inputMode="numeric" value={level}
          onChange={event => setLevel(event.target.value)} />
      </label>
      <label>Обозначение
        <input type="text" value={designation} onChange={event => setDesignation(event.target.value)} />
      </label>
      <div className="corpus-ui-meta-actions">
        <button type="submit" className="erp-btn erp-primary" disabled={save.isPending}>
          {save.isPending ? 'Сохраняем…' : 'Сохранить'}
        </button>
        {save.isSuccess && !save.isPending && <span role="status">Сохранено. Запустите анализ заново.</span>}
        {document.metadata_edited && !save.isSuccess && <span>Изменено вручную</span>}
      </div>
      {save.error && <p role="alert">Не удалось сохранить. {save.error.message}</p>}
    </form>
  )
}
