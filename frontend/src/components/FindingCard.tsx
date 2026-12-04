import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../api/client'
import {
  RULE_LABELS,
  SEVERITY_LABELS,
  SUBTYPE_LABELS,
  TYPE_LABELS,
  VERDICT_LABELS,
} from '../api/labels'
import type { Claim, Decision, DecisionIn, Document, Finding, Span } from '../api/types'

type DocumentsById = Record<string, Document>
type CardProps = { finding: Finding; documents: DocumentsById }

function fileName(documents: DocumentsById, docId: string): string {
  return documents[docId]?.file_name ?? docId
}

function claimValue(claim: Claim): string | undefined {
  return claim.value?.raw || claim.modality?.raw || claim.references[0]?.raw || undefined
}

function SpanQuote({
  span, documents, caption, value,
}: {
  span: Span
  documents: DocumentsById
  caption: string
  value?: string
}) {
  const document = documents[span.doc_id]
  return (
    <figure className="quote" data-testid="quote">
      <figcaption>
        <span className="quote__caption">{caption}</span>
        {value && <strong className="quote__value">{value}</strong>}
        <span className="quote__file">{fileName(documents, span.doc_id)}</span>
        <span className="quote__meta quote__edition">
          {document?.designation && `${document.designation} · `}
          {document?.version_date ? (
            <time dateTime={document.version_date} title="Дата редакции">
              {document.version_date.split('-').reverse().join('.')}
            </time>
          ) : 'Дата редакции неизвестна'}
        </span>
        <span className="quote__meta quote__location">
          {span.clause_label || (span.clause && `п. ${span.clause}`)}
          {span.page != null && ` · стр. ${span.page}`}
          {span.line != null && ` · строка ${span.line}`}
        </span>
      </figcaption>
      <blockquote>{span.quote}</blockquote>
    </figure>
  )
}

function Resolution({ finding, documents }: CardProps) {
  const { resolution, proposal } = finding
  if (resolution.requires_expert) {
    return (
      <section className="card__block card__block--expert" aria-label="Решение">
        <h3>Требуется решение эксперта</h3>
        <p>{resolution.reason}</p>
        {resolution.hints.length > 0 && (
          <ul>
            {resolution.hints.map((hint) => <li key={hint}>{hint}</li>)}
          </ul>
        )}
        {resolution.missing_data.length > 0 && (
          <p className="muted">Нужны дополнительные данные — {resolution.missing_data.join(', ')}</p>
        )}
      </section>
    )
  }
  if (proposal) {
    return (
      <section className="card__block card__block--proposal" aria-label="Решение">
        <h3>Предложенная правка</h3>
        <p className="proposal__target">
          {fileName(documents, proposal.target_doc_id)}
          {proposal.target_clause && ` · п. ${proposal.target_clause}`}
        </p>
        {proposal.replace_from && proposal.replace_to && (
          <p className="diff">
            <del>{proposal.replace_from}</del> <span aria-hidden="true">→</span> <ins>{proposal.replace_to}</ins>
          </p>
        )}
        <p>{proposal.text}</p>
      </section>
    )
  }
  return (
    <section className="card__block" aria-label="Решение">
      <h3>Правка не предложена</h3>
      <p>{resolution.reason || finding.explanation}</p>
    </section>
  )
}

const DECISION_LABELS: Record<Decision['action'], string> = {
  accept: 'Принято',
  reject: 'Отклонено',
  edit: 'Решение сохранено',
}

function DecisionButtons({ finding }: { finding: Finding }) {
  const queryClient = useQueryClient()
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(finding.proposal?.text ?? '')
  const decide = useMutation({
    mutationFn: (body: DecisionIn) => api.decide(finding.run_id, finding.finding_id, body),
    onSuccess: (decision) => {
      const key = ['findings', decision.run_id]
      queryClient.setQueriesData<Finding[]>({ queryKey: key }, (current) =>
        current?.map((row) => row.finding_id === decision.finding_id ? { ...row, decision } : row),
      )
      void queryClient.invalidateQueries({ queryKey: key })
      void queryClient.invalidateQueries({ queryKey: ['admin-metrics'] })
    },
  })
  const saved = finding.decision ?? decide.data
  if (saved) {
    return (
      <div className="decision-status" role="status">
        <strong>{DECISION_LABELS[saved.action]}</strong>
        {saved.final_text && <p>{saved.final_text}</p>}
      </div>
    )
  }
  const manual = finding.resolution.requires_expert
  return (
    <div className="actions" aria-busy={decide.isPending}>
      {!manual && (
        <button type="button" disabled={decide.isPending} onClick={() => decide.mutate({ action: 'accept', user: 'expert' })}>
          {finding.proposal ? 'Принять' : 'Подтвердить вывод'}
        </button>
      )}
      <button type="button" className="secondary" disabled={decide.isPending} onClick={() => decide.mutate({ action: 'reject', user: 'expert' })}>
        Отклонить
      </button>
      <button
        type="button" className={manual ? '' : 'secondary'} aria-expanded={editing}
        disabled={decide.isPending} onClick={() => setEditing(!editing)}
      >
        {manual ? 'Записать решение' : 'Изменить'}
      </button>
      {editing && (
        <form
          className="actions__edit"
          onSubmit={(event) => {
            event.preventDefault()
            if (text.trim() && !decide.isPending) {
              decide.mutate({ action: 'edit', final_text: text.trim(), user: 'expert' })
            }
          }}
        >
          <label>
            Текст решения
            <textarea value={text} onChange={(event) => setText(event.target.value)} rows={3} />
          </label>
          <button type="submit" disabled={!text.trim() || decide.isPending}>Сохранить решение</button>
        </form>
      )}
      {decide.isPending && <span role="status">Сохраняем решение…</span>}
      {decide.error && <p role="alert">Ошибка сохранения. {decide.error.message}</p>}
    </div>
  )
}

export function FindingCard({ finding, documents }: CardProps) {
  const claim = finding.claim_a
  const subject = claim.attribute || claim.term || claim.action || SUBTYPE_LABELS[finding.subtype]
  return (
    <article className="card" data-verdict={finding.verdict} aria-label={finding.finding_id}>
      <header className="card__header">
        <span className="badge" data-verdict={finding.verdict}>{VERDICT_LABELS[finding.verdict]}</span>
        <span className="card__id">{finding.finding_id}</span>
      </header>
      <div className="card__subject">
        <h2 className="card__title">{subject.charAt(0).toUpperCase() + subject.slice(1)}</h2>
        {claim.entity && <p className="card__entity muted">{claim.entity}</p>}
      </div>
      <div className="quotes">
        {[finding.claim_a, finding.claim_b].map((side, index) => {
          const { resolution } = finding
          const preferred = !resolution.requires_expert && (
            resolution.winner_claim_id
              ? resolution.winner_claim_id === side.claim_id
              : finding.claim_a.doc_id !== finding.claim_b.doc_id && resolution.winner_doc_id === side.doc_id
          )
          return (
            <SpanQuote
              key={side.claim_id}
              span={side.span}
              documents={documents}
              value={claimValue(side)}
              caption={preferred ? 'Выбранный вариант' : `Источник ${index === 0 ? 'А' : 'Б'}`}
            />
          )
        })}
      </div>
      <Resolution finding={finding} documents={documents} />
      <DecisionButtons key={`${finding.run_id}-${finding.finding_id}`} finding={finding} />
      <details className="card__details">
        <summary>Основание решения</summary>
        <dl className="facts">
          <div><dt>Тип</dt><dd>{TYPE_LABELS[finding.type]}</dd></div>
          <div><dt>Подтип</dt><dd>{SUBTYPE_LABELS[finding.subtype]}</dd></div>
          <div><dt>Критичность</dt><dd>{finding.severity ? SEVERITY_LABELS[finding.severity] : '—'}</dd></div>
          <div><dt>Уверенность</dt><dd>{Math.round(finding.confidence * 100)}%</dd></div>
          <div><dt>Правило</dt><dd>{finding.resolution.rule ? RULE_LABELS[finding.resolution.rule] : '—'}</dd></div>
        </dl>
        <section className="card__block">
          <h3>Решающее условие</h3>
          <p>{finding.decisive_condition}</p>
          {finding.proposal && !finding.resolution.requires_expert && <p>{finding.resolution.reason}</p>}
        </section>
        <p>{finding.explanation}</p>
        <ol className="trace">
          {finding.rule_trace.map((step) => (
            <li key={step.code} data-outcome={step.outcome}>
              <strong>{step.title}.</strong> {step.detail}
            </li>
          ))}
        </ol>
        {finding.supporting_spans.length > 0 && (
          <div className="quotes quotes--supporting">
            {finding.supporting_spans.map((span) => (
              <SpanQuote
                key={`${span.doc_id}-${span.start}`} span={span}
                documents={documents} caption="Дополнительный источник"
              />
            ))}
          </div>
        )}
      </details>
    </article>
  )
}
