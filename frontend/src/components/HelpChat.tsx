import { useMutation, useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { api, useMocks } from '../api/client'
import type { HelpAnswer, HelpQuestion, HelpTurn } from '../api/types'
import '../styles/help-chat.css'

const MAX_QUESTION = 500
const SUGGESTIONS = 3

type Message = { role: HelpTurn['role']; text: string; source?: HelpAnswer['source'] }

const SOURCE_LABEL: Partial<Record<HelpAnswer['source'], string>> = { llm: 'ответ модели', faq: 'из справки', run: 'по данным проверки' }

function RobotIcon() {
  return <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M12 3.5V6" />
    <circle cx="12" cy="2.6" r="1" />
    <rect x="4" y="6" width="16" height="12.5" rx="4" />
    <path d="M2 11.2v3M22 11.2v3M10 15.2h4" />
    <circle cx="9" cy="11.4" r="1.25" fill="currentColor" stroke="none" />
    <circle cx="15" cy="11.4" r="1.25" fill="currentColor" stroke="none" />
  </svg>
}

function CloseIcon() {
  return <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
    <path d="M6 6l12 12M18 6 6 18" />
  </svg>
}

/** Плавающий помощник: круглая кнопка в углу открывает чат на любой странице. */
export function HelpChat({ open, onOpenChange, runId, findingId }: {
  open: boolean; onOpenChange: (open: boolean) => void; runId?: string; findingId?: string
}) {
  const [messages, setMessages] = useState<Message[]>([])
  const [draft, setDraft] = useState('')
  const log = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const toggle = useRef<HTMLButtonElement>(null)
  const topics = useQuery({ queryKey: ['help-topics'], queryFn: api.listHelpTopics, enabled: open })
  const ask = useMutation({ mutationFn: (body: HelpQuestion) => api.askHelp(body) })

  useEffect(() => {
    if (open) input.current?.focus()
  }, [open])

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [messages.length, ask.isPending, open])

  function close() {
    onOpenChange(false)
    toggle.current?.focus()
  }

  function closeOnEscape(event: KeyboardEvent) {
    if (event.key === 'Escape') close()
  }

  function send(question: string) {
    const text = question.trim()
    if (!text || ask.isPending) return
    const history = messages.slice(-6).map(({ role, text }) => ({ role, text: text.slice(0, 1200) }))
    ask.mutate({ question: text, ...(history.length && { history }),
      ...(runId && { run_id: runId }), ...(findingId && { finding_id: findingId }) }, {
      onSuccess: (answer) => {
        setMessages((current) => [...current, { role: 'user', text }, { role: 'assistant', text: answer.answer, source: answer.source }])
        setDraft('')
      },
    })
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    send(draft)
  }

  const context = runId && !useMocks
  const suggestions = context
    ? findingId
      ? ['Почему возникло расхождение?', 'Какие пункты сравнивались?', 'Какую правку предлагает система?']
      : ['Какие документы сравнивались?', 'Сколько противоречий найдено?', 'Какие находки ещё требуют решения?']
    : (topics.data ?? []).slice(0, SUGGESTIONS).map(topic => topic.question)
  return <div className="hc">
    {open && <section id="help-chat-panel" className="hc-panel" role="dialog" aria-labelledby="help-chat-title" onKeyDown={closeOnEscape}>
      <header className="hc-head">
        <span className="hc-avatar" aria-hidden="true"><RobotIcon /></span>
        <div><h2 id="help-chat-title">Помощник</h2><p>{context ? [runId, findingId].filter(Boolean).join(' · ') : 'Справка по работе программы'}</p></div>
      </header>
      <div ref={log} className="hc-log" role="log" aria-live="polite" aria-label="Диалог с помощником">
        {messages.length === 0 && <p className="hc-empty">{context
          ? 'Задайте свой вопрос о документах, находках или решениях этой проверки.'
          : 'Спросите, как загрузить документы, разобрать находки или выгрузить отчёт.'}</p>}
        {messages.map((message, index) => <div key={index} className="hc-msg" data-role={message.role}>
          <p>{message.text}</p>
          {message.source && SOURCE_LABEL[message.source] && <span className="hc-tag">{SOURCE_LABEL[message.source]}</span>}
        </div>)}
        {ask.isPending && <p className="hc-status">Ищем ответ…</p>}
      </div>
      {ask.isError && <p className="hc-error" role="alert">Не удалось получить ответ. Попробуйте ещё раз.</p>}
      {!messages.length && suggestions.length > 0 && <div className="hc-chips" aria-label="Частые вопросы">
        {suggestions.map(question => <button key={question} type="button" className="hc-chip" disabled={ask.isPending} onClick={() => send(question)}>{question}</button>)}
      </div>}
      <form className="hc-form" onSubmit={submit}>
        <label className="hc-label" htmlFor="help-chat-question">Ваш вопрос</label>
        <div className="hc-row">
          <input ref={input} id="help-chat-question" type="text" maxLength={MAX_QUESTION} value={draft} readOnly={ask.isPending} placeholder="Напишите вопрос" onChange={(event) => setDraft(event.target.value)} autoComplete="off" />
          <button type="submit" className="hc-send" disabled={ask.isPending || !draft.trim()}>Отправить</button>
        </div>
        <p className="hc-warning">Не вставляйте в чат текст документов</p>
      </form>
    </section>}
    <button ref={toggle} type="button" className="hc-toggle" aria-label={open ? 'Закрыть помощника' : 'Открыть помощника'}
      aria-expanded={open} aria-controls={open ? 'help-chat-panel' : undefined} onClick={() => (open ? close() : onOpenChange(true))}>
      {open ? <CloseIcon /> : <RobotIcon />}
    </button>
  </div>
}
