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
import type { Document, Finding, Span } from '../api/types'

type DocumentsById = Record<string, Document>

function fileName(documents: DocumentsById, docId: string): string {
  return documents[docId]?.file_name ?? docId
}

function SpanQuote({
  span,
  documents,
  caption,
}: {
  span: Span
  documents: DocumentsById
  caption: string
}) {
  const document = documents[span.doc_id]
  return (
    <figure className="quote" data-testid="quote">
      <figcaption>
        <span className="quote__caption">{caption}</span>
        <span className="quote__file">{fileName(documents, span.doc_id)}</span>
        {document?.designation && <span className="quote__meta">{document.designation}</span>}
        <span className="quote__meta">
          {span.clause_label}
          {span.line != null && ` · строка ${span.line}`}
        </span>
      </figcaption>
      <blockquote>{span.quote}</blockquote>
    </figure>
  )
}

function Resolution({ finding, documents }: { finding: Finding; documents: DocumentsById }) {
  const { resolution, proposal } = finding
  if (resolution.requires_expert) {
    return (
      <section className="card__block card__block--expert" aria-label="Решение">
        <h3>Требуется решение эксперта</h3>
        <p>{resolution.reason}</p>
        {resolution.hints.length > 0 && (
          <ul>
            {resolution.hints.map((hint) => (
              <li key={hint}>{hint}</li>
            ))}
          </ul>
        )}
        {resolution.missing_data.length > 0 && (
          <p className="muted">Не хватает: {resolution.missing_data.join('; ')}</p>
        )}
      </section>
    )
  }
  if (proposal) {
    return (
      <section className="card__block card__block--proposal" aria-label="Решение">
        <h3>Предложенная правка</h3>
        <p>
          В {fileName(documents, proposal.target_doc_id)}
          {proposal.target_clause && `, п. ${proposal.target_clause}`}:
        </p>
        {proposal.replace_from && proposal.replace_to ? (
          <p className="diff">
            <del>{proposal.replace_from}</del> → <ins>{proposal.replace_to}</ins>
          </p>
        ) : null}
        <p>{proposal.text}</p>
        {resolution.reason && <p className="muted">{resolution.reason}</p>}
      </section>
    )
  }
  return (
    <section className="card__block" aria-label="Решение">
      <h3>Правка не нужна</h3>
      <p>{resolution.reason || finding.explanation}</p>
    </section>
  )
}

function DecisionButtons({ finding }: { finding: Finding }) {
  const queryClient = useQueryClient()
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(finding.proposal?.text ?? '')
  const decide = useMutation({
    mutationFn: (body: Parameters<typeof api.decide>[2]) =>
      api.decide(finding.run_id, finding.finding_id, body),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['findings', finding.run_id] }),
  })
  if (finding.decision) {
    return (
      <p className="muted" role="status">
        Решение: {finding.decision.action}
        {finding.decision.final_text && ` — «${finding.decision.final_text}»`}
      </p>
    )
  }
  return (
    <div className="actions">
      <button type="button" onClick={() => decide.mutate({ action: 'accept', user: 'expert' })}>
        Принять
      </button>
      <button type="button" className="secondary" onClick={() => decide.mutate({ action: 'reject', user: 'expert' })}>
        Отклонить
      </button>
      <button type="button" className="secondary" onClick={() => setEditing(!editing)}>
        Изменить
      </button>
      {editing && (
        <form
          className="actions__edit"
          onSubmit={(event) => {
            event.preventDefault()
            decide.mutate({ action: 'edit', final_text: text, user: 'expert' })
          }}
        >
          <textarea value={text} onChange={(event) => setText(event.target.value)} rows={3} />
          <button type="submit" disabled={!text.trim()}>
            Сохранить правку
          </button>
        </form>
      )}
      {decide.error && <p role="alert">{decide.error.message}</p>}
    </div>
  )
}

export function FindingCard({
  finding,
  documents,
}: {
  finding: Finding
  documents: DocumentsById
}) {
  const percent = Math.round(finding.confidence * 100)
  return (
    <article className="card" data-verdict={finding.verdict} aria-label={finding.finding_id}>
      <header className="card__header">
        <span className="badge" data-verdict={finding.verdict}>
          {VERDICT_LABELS[finding.verdict]}
        </span>
        <span className="card__subtype">{SUBTYPE_LABELS[finding.subtype]}</span>
        <span className="card__id">{finding.finding_id}</span>
      </header>

      <dl className="facts">
        <div>
          <dt>Тип</dt>
          <dd>{TYPE_LABELS[finding.type]}</dd>
        </div>
        <div>
          <dt>Критичность</dt>
          <dd>{finding.severity ? SEVERITY_LABELS[finding.severity] : '—'}</dd>
        </div>
        <div>
          <dt>Уверенность</dt>
          <dd>{percent}%</dd>
        </div>
        <div>
          <dt>Правило</dt>
          <dd>{finding.resolution.rule ? RULE_LABELS[finding.resolution.rule] : '—'}</dd>
        </div>
      </dl>

      <section className="card__block" aria-label="Решающее условие">
        <h3>Решающее условие</h3>
        <p>{finding.decisive_condition}</p>
      </section>

      <div className="quotes">
        <SpanQuote span={finding.claim_a.span} documents={documents} caption="Фрагмент A" />
        <SpanQuote span={finding.claim_b.span} documents={documents} caption="Фрагмент B" />
      </div>
      {finding.supporting_spans.length > 0 && (
        <div className="quotes quotes--supporting">
          {finding.supporting_spans.map((span) => (
            <SpanQuote
              key={`${span.doc_id}-${span.start}`}
              span={span}
              documents={documents}
              caption="Дополнительный источник"
            />
          ))}
        </div>
      )}

      <Resolution finding={finding} documents={documents} />

      <section className="card__block" aria-label="Объяснение">
        <h3>Почему</h3>
        <p>{finding.explanation}</p>
        <ol className="trace">
          {finding.rule_trace.map((step) => (
            <li key={step.code} data-outcome={step.outcome}>
              <strong>{step.title}.</strong> {step.detail}
            </li>
          ))}
        </ol>
      </section>

      <DecisionButtons finding={finding} />
    </article>
  )
}
