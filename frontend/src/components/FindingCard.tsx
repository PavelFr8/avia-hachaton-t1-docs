import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, type MouseEvent } from 'react'
import { api } from '../api/client'
import { RULE_LABELS, SEVERITY_LABELS, SUBTYPE_LABELS, TYPE_LABELS } from '../api/labels'
import type { Claim, Decision, DecisionIn, Document, Finding, Span } from '../api/types'
import { evidenceValue, preferredClaim, sourceChoiceText } from './reviewPresentation'

type Documents = Record<string, Document>
type CardProps = { finding: Finding; documents: Documents }
const decisionLabels: Record<Decision['action'], string> = { accept: 'Принято', reject: 'Отклонено', edit: 'Решение сохранено' }

function FileIcon() {
  return <svg className="rv-file-icon" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" aria-hidden="true"><path d="M5 2h10l5 5v15H5z M14 2v6h6 M8 12h8 M8 16h6"/></svg>
}

function Quotation({ text, value }: { text: string; value?: string }) {
  const pos = value ? text.indexOf(value) : -1
  if (!value || pos < 0) return <>{text}</>
  return <>{text.slice(0, pos)}<mark>{value}</mark>{text.slice(pos + value.length)}</>
}

function SourceDialog({ span, name, runId, onClose }: { span: Span; name: string; runId: string; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const highlight = useRef<HTMLElement>(null)
  const source = useQuery({ queryKey: ['run-document-text', runId, span.doc_id], queryFn: () => api.getDocumentText(span.doc_id, runId) })
  useEffect(() => {
    const node = dialog.current
    if (!node) return
    const opener = window.document.activeElement as HTMLElement | null
    if (node.showModal) node.showModal()
    else node.setAttribute('open', '')
    return () => { if (node.close) node.close(); opener?.focus() }
  }, [])
  useEffect(() => {
    highlight.current?.scrollIntoView?.({ block: 'center' })
  }, [source.data])
  const chars = Array.from(source.data?.source_text ?? '')
  const exact = chars.slice(span.start, span.end).join('') === span.quote
  return <dialog ref={dialog} className="rv-dialog" aria-label={name} onCancel={onClose} onClick={e => { if (e.target === e.currentTarget) onClose() }}>
    <header><div><h2>{name}</h2><p>{span.clause_label}</p></div><button type="button" className="rv-btn" aria-label="Закрыть источник" onClick={onClose}>Закрыть</button></header>
    {source.isLoading && <p role="status">Загружаем исходный текст…</p>}
    {source.error && <p role="alert">Не удалось открыть источник. {source.error.message}</p>}
    {source.data && <div className="rv-paper"><pre>{exact ? <>{chars.slice(0, span.start).join('')}<mark ref={highlight}>{span.quote}</mark>{chars.slice(span.end).join('')}</> : source.data.source_text}</pre>
      {!exact && <p role="status">Цитата по этому адресу в тексте не найдена.</p>}</div>}
  </dialog>
}

/** Тексты без повторов: сравнение без регистра и знаков препинания. */
function uniqueTexts(texts: string[]): string[] {
  const seen: string[] = []
  const result: string[] = []
  for (const text of texts) {
    const key = text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim()
    if (seen.some(other => other === key || (key && other.includes(key)))) {
      if (!result.length) result.push(text)
      continue
    }
    seen.push(key)
    result.push(text)
  }
  return result
}

export function FindingCard({ finding, documents }: CardProps) {
  const { proposal, resolution, claim_a, claim_b } = finding
  const recommendation = finding.recommendation ?? null
  const winner = preferredClaim(finding)
  const [selected, setSelected] = useState<string | undefined>(winner?.claim_id)
  const [mode, setMode] = useState<'short' | 'context'>('short')
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(proposal?.text ?? '')
  const [comment, setComment] = useState('')
  const [openSpan, setOpenSpan] = useState<Span>()
  const sourceControls = useRef<(HTMLInputElement | null)[]>([])
  const customButton = useRef<HTMLButtonElement>(null)
  const saveButton = useRef<HTMLButtonElement>(null)
  const queryClient = useQueryClient()
  const decide = useMutation({
    mutationFn: (body: DecisionIn) => api.decide(finding.run_id, finding.finding_id, body),
    onSuccess: decision => {
      const key = ['findings', decision.run_id]
      queryClient.setQueriesData<Finding[]>({ queryKey: key }, current => current?.map(row => row.finding_id === decision.finding_id ? { ...row, decision } : row))
      void queryClient.invalidateQueries({ queryKey: key })
      void queryClient.invalidateQueries({ queryKey: ['requirement-groups', decision.run_id] })
      void queryClient.invalidateQueries({ queryKey: ['decisions'] })
      void queryClient.invalidateQueries({ queryKey: ['admin-metrics'] })
    },
  })
  const saved = finding.decision ?? decide.data
  useEffect(() => {
    if (openSpan || saved) return
    const handleShortcut = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.isComposing || event.repeat) return
      if (document.querySelector('dialog[open], [role="dialog"][aria-modal="true"]')) return
      if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
        if (saveButton.current && !saveButton.current.disabled) {
          event.preventDefault()
          saveButton.current.click()
        }
        return
      }
      if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return
      if (event.target instanceof HTMLElement && (event.target.isContentEditable || event.target.closest('input, textarea, select, dialog'))) return
      const control = event.key === '3' ? customButton.current : ['1', '2'].includes(event.key) ? sourceControls.current[Number(event.key) - 1] : null
      if (control && !control.disabled) {
        event.preventDefault()
        control.click()
      }
    }
    window.addEventListener('keydown', handleShortcut)
    return () => window.removeEventListener('keydown', handleShortcut)
  }, [openSpan, saved])
  const name = (span: Span) => documents[span.doc_id]?.file_name ?? span.doc_id
  const chosen = [claim_a, claim_b].find(c => c.claim_id === selected)
  const alternative = chosen && chosen.claim_id !== winner?.claim_id
  const preview = editing ? text : alternative
    ? sourceChoiceText(name(chosen.span), chosen)
    : proposal?.text ?? resolution.reason
  const manual = resolution.requires_expert
  const canChooseSource = Boolean(proposal || (manual && (finding.verdict === 'conflict' || finding.verdict === 'insufficient_data')))
  const recommended = (claim: Claim) => manual && Boolean(recommendation?.claim_ids.includes(claim.claim_id))
  const offerRecommendation = manual && recommendation && !editing && !alternative
  // Рекомендация уже отвечает на вопрос «чего не хватает»; повторы не выводим.
  const expertNotes = uniqueTexts([
    resolution.reason ?? '',
    ...(recommendation ? [] : resolution.missing_data),
    ...resolution.hints,
  ]).slice(1)
  const winningDocId = winner?.doc_id ?? resolution.winner_doc_id
  const winningSpan = winner?.span ?? finding.supporting_spans.find(span => span.doc_id === winningDocId)
  const targetSpan = proposal && [claim_a.span, claim_b.span].find(span =>
    span.doc_id === proposal.target_doc_id && span.clause === proposal.target_clause)
  const save = (action: DecisionIn['action'], finalText = preview) => {
    if (decide.isPending) return
    decide.mutate({ action, user: 'expert', ...(comment.trim() ? { comment: comment.trim() } : {}), ...(action === 'edit' ? { final_text: finalText.trim() } : {}) })
  }
  function selectClaim(claim: Claim) {
    setSelected(claim.claim_id)
    setEditing(false)
  }
  return <article className="rv-card" aria-label={finding.finding_id}>
    <div className="rv-tools"><span>{TYPE_LABELS[finding.type]}{finding.severity && ` · ${SEVERITY_LABELS[finding.severity]} критичность`}</span>
      <div className="rv-switch" role="group" aria-label="Отображение источников">
        <button type="button" aria-pressed={mode === 'short'} onClick={() => setMode('short')}>Кратко</button>
        <button type="button" aria-pressed={mode === 'context'} onClick={() => setMode('context')}>С контекстом</button>
      </div>
    </div>
    <div className="rv-board">
      <section className="rv-proposal" aria-label="Решение">
        <h3>{manual ? 'Требуется решение эксперта' : proposal ? 'Предложенная правка' : 'Вывод проверки'}</h3>
        {proposal && !manual && <>
          <dl className="rv-replacement">
            <dt>Где изменить</dt>
            <dd>{documents[proposal.target_doc_id]?.file_name ?? proposal.target_doc_id}{proposal.target_clause && ` · ${targetSpan?.clause_label ?? 'п. ' + proposal.target_clause}`}</dd>
            {proposal.replace_from && proposal.replace_to && <>
              <dt>Заменить</dt><dd><del>{proposal.replace_from}</del></dd>
              <dt>На</dt><dd><ins>{proposal.replace_to}</ins></dd>
            </>}
            {winningDocId && <>
              <dt>Источник выбранной формулировки</dt>
              <dd>{documents[winningDocId]?.file_name ?? winningDocId}{winningSpan && ` · ${winningSpan.clause_label}`}</dd>
            </>}
            {resolution.reason && <><dt>Основание выбора</dt><dd>{resolution.reason}</dd></>}
          </dl>
          {proposal.replace_from && proposal.replace_to
            ? <details><summary>Текст предложения</summary><p>{proposal.text}</p></details>
            : <p>{proposal.text}</p>}
        </>}
        {(manual || !proposal) && resolution.reason && <p>{resolution.reason}</p>}
        {manual && expertNotes.length > 0 && <ul>{expertNotes.map(note => <li key={note}>{note}</li>)}</ul>}
      </section>
      <div className="rv-sources">{[claim_a, claim_b].map((claim, index) => {
        const span = claim.span
        const value = evidenceValue(claim)
        const doc = documents[span.doc_id]
        const ValueRow = !saved && canChooseSource ? 'label' : 'div'
        const selectedSource = !saved && !editing && selected === claim.claim_id && canChooseSource
        const selectable = !saved && canChooseSource && !decide.isPending
        // Весь лист выбирает вариант; кнопки и сама радиокнопка работают как обычно.
        const selectFromSheet = (event: MouseEvent<HTMLElement>) => {
          if ((event.target as HTMLElement).closest('button, input, label, a')) return
          selectClaim(claim)
        }
        return <figure key={claim.claim_id} className="rv-sheet" data-preferred={selectedSource} data-selectable={selectable} data-testid="quote"
          onClick={selectable ? selectFromSheet : undefined}>
          {mode === 'context' && <figcaption><FileIcon/><div><strong>{name(span)}</strong><small>{span.clause_label}
            {span.page != null && ` · стр. ${span.page}`}{span.line != null && ` · строка ${span.line}`}
            {doc?.version_date && <> · <time dateTime={doc.version_date}>{doc.version_date.split('-').reverse().join('.')}</time></>}
          </small></div></figcaption>}
          <ValueRow className="rv-value" data-selected={selectedSource}>
            {!saved && canChooseSource && <input ref={node => { sourceControls.current[index] = node }} type="radio" name={`source-${finding.finding_id}`} checked={selectedSource} disabled={decide.isPending}
              aria-label={`Выбрать вариант из ${name(span)}`} onChange={() => selectClaim(claim)}/>}
            <div><strong className={value && value.length > 42 ? 'rv-long' : ''}>{value ?? claim.term ?? claim.attribute ?? `Вариант ${index ? 'Б' : 'А'}`}</strong>
              {selectedSource || (saved?.action === 'accept' && winner?.claim_id === claim.claim_id) ? <small>Выбранный вариант</small> : winner?.claim_id === claim.claim_id ? <small>Выбор по правилу</small> : recommended(claim) && <small className="rv-recommended">Рекомендуется</small>}</div>
          </ValueRow>
          {mode === 'context' && <blockquote><Quotation text={span.quote} value={value}/></blockquote>}
          <button type="button" className="rv-link rv-source-link" onClick={() => setOpenSpan(span)}>Открыть источник <span aria-hidden="true">↗</span></button>
        </figure>
      })}</div>
      <div className="rv-decisions" aria-busy={decide.isPending}>
        {saved ? <div className="rv-saved" role="status"><span aria-hidden="true">✓ &nbsp;</span><strong>{decisionLabels[saved.action]}</strong>{saved.final_text && <p>{saved.final_text}</p>}{saved.comment && <p>{saved.comment}</p>}</div> : <>
          <button ref={customButton} type="button" className="rv-btn rv-custom" aria-expanded={editing} onClick={() => setEditing(!editing)} disabled={decide.isPending}>
            <span aria-hidden="true">{editing ? '◉' : '○'}</span> {manual ? 'Записать решение' : 'Изменить'}
          </button>
          {editing && <label className="rv-field">Текст решения<textarea value={text} onChange={e => setText(e.target.value)} rows={3}/></label>}
          <details className="rv-comment"><summary>＋ &nbsp; Комментарий</summary><label className="rv-field">Комментарий к решению<textarea rows={2} value={comment} onChange={e => setComment(e.target.value)}/></label></details>
        </>}
          {manual && recommendation && <div className="rv-recommendation" role="note" aria-label="Рекомендация">
            <h4>Рекомендация</h4>
            <p>{recommendation.text}</p>
            <small>Подсказка, решение за экспертом{recommendation.text_source === 'llm' && ' · текст: модель'}</small>
          </div>}
        {!saved && alternative && !editing && <p className="rv-choice-preview">{preview}</p>}
        {!saved && <div className="rv-actions">
          {offerRecommendation && <button ref={saveButton} aria-keyshortcuts="Control+Enter Meta+Enter" type="button" className="rv-btn rv-primary" disabled={decide.isPending}
            onClick={() => save('edit', recommendation.proposal?.text ?? recommendation.text)}>
            Принять рекомендацию <kbd aria-hidden="true">Ctrl ↵</kbd>
          </button>}
          {(!manual || editing || alternative) && <button ref={saveButton} aria-keyshortcuts="Control+Enter Meta+Enter" type="button" className="rv-btn rv-primary" disabled={decide.isPending || ((editing || alternative) && !preview.trim())} onClick={() => save(editing || alternative ? 'edit' : 'accept')}>
            {editing || alternative ? 'Сохранить решение' : proposal ? 'Принять' : 'Подтвердить вывод'} <kbd aria-hidden="true">Ctrl ↵</kbd>
          </button>}
          <button type="button" className="rv-link" disabled={decide.isPending} onClick={() => save('reject')}>Отклонить</button>
          {mode === 'context' && <small>Исходные файлы сохраняются без изменений.</small>}
        </div>}
        {decide.isPending && <p role="status">Сохраняем решение…</p>}
        {decide.error && <p role="alert">Ошибка сохранения. {decide.error.message}</p>}
      </div>
    </div>
    <details className="rv-details"><summary>Основание решения</summary>
      <div className="rv-facts"><span>{SUBTYPE_LABELS[finding.subtype]}</span><span>{Math.round(finding.confidence * 100)}%</span>{resolution.rule && <span>{RULE_LABELS[resolution.rule]}</span>}</div>
      <p>{finding.decisive_condition}</p><p>{finding.explanation}</p>
      <ol>{finding.rule_trace.map(step => <li key={step.code}><strong>{step.title}. </strong>{step.detail}</li>)}</ol>
      {finding.supporting_spans.map(span => <figure key={span.doc_id + span.start} className="rv-extra"><figcaption>{name(span)} · {span.clause_label}</figcaption><blockquote>{span.quote}</blockquote><button className="rv-link" onClick={() => setOpenSpan(span)}>Открыть источник ↗</button></figure>)}
    </details>
    {openSpan && <SourceDialog span={openSpan} name={name(openSpan)} runId={finding.run_id} onClose={() => setOpenSpan(undefined)}/>}
  </article>
}
