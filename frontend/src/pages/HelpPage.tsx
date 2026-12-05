import { useMutation, useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import type { HelpAnswer, HelpQuestion, HelpTurn } from '../api/types'
import '../styles/help.css'

const MAX_QUESTION = 500
const MAX_HISTORY = 6
const SUGGESTIONS = 4

type Message = { role: HelpTurn['role']; text: string; source?: HelpAnswer['source'] }

const SOURCE_LABEL: Partial<Record<HelpAnswer['source'], string>> = { llm: 'ответ модели', faq: 'из справки' }

export function HelpPage() {
  const [messages, setMessages] = useState<Message[]>([])
  const [draft, setDraft] = useState('')
  const log = useRef<HTMLDivElement>(null)
  const topics = useQuery({ queryKey: ['help-topics'], queryFn: api.listHelpTopics })
  const ask = useMutation({ mutationFn: (body: HelpQuestion) => api.askHelp(body) })

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [messages.length, ask.isPending])

  function send(question: string) {
    const text = question.trim()
    if (!text || ask.isPending) return
    const history = messages.slice(-MAX_HISTORY).map(({ role, text: turn }) => ({ role, text: turn }))
    ask.mutate({ question: text, history }, {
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

  const list = topics.data ?? []
  return <section className="studio-container studio-section help">
    <h1>Помощь</h1>
    <div className="help-chat">
      <div ref={log} className="help-log" role="log" aria-live="polite" aria-label="Диалог с помощником">
        {messages.length === 0 && <p className="help-empty">Задайте вопрос о работе со «Сборщиком правок» или выберите подсказку.</p>}
        {messages.map((message, index) => <div key={index} className="help-msg" data-role={message.role}>
          <p>{message.text}</p>
          {message.source && SOURCE_LABEL[message.source] && <span className="help-tag">{SOURCE_LABEL[message.source]}</span>}
        </div>)}
        {ask.isPending && <p className="help-status">Ищу ответ…</p>}
      </div>
      {ask.isError && <p className="help-error" role="alert">Не удалось получить ответ. Попробуйте ещё раз.</p>}
      {list.length > 0 && <div className="help-chips" aria-label="Частые вопросы">
        {list.slice(0, SUGGESTIONS).map((topic) => <button key={topic.topic_id} type="button" className="help-chip" disabled={ask.isPending} onClick={() => send(topic.question)}>{topic.question}</button>)}
      </div>}
      <form className="help-form" onSubmit={submit}>
        <label htmlFor="help-question">Ваш вопрос</label>
        <div className="help-row">
          <input id="help-question" type="text" maxLength={MAX_QUESTION} value={draft} onChange={(event) => setDraft(event.target.value)} autoComplete="off" />
          <button type="submit" className="rv-btn rv-primary" disabled={ask.isPending || !draft.trim()}>Отправить</button>
        </div>
        <p className="help-warning">Не вставляйте в чат текст документов</p>
      </form>
    </div>
    <h2>Темы</h2>
    {topics.isError && <p className="help-error" role="alert">Не удалось загрузить темы справки.</p>}
    <div className="help-topics">
      {list.map((topic) => <details key={topic.topic_id}><summary>{topic.question}</summary><p>{topic.answer}</p></details>)}
    </div>
    <Link className="help-link" to="/documents">Новая проверка →</Link>
  </section>
}
