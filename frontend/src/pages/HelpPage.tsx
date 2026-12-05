import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import '../styles/help.css'

/** Справка: вопросы и ответы. Свободные вопросы — помощнику в углу экрана. */
export function HelpPage({ onAskAssistant }: { onAskAssistant: () => void }) {
  const topics = useQuery({ queryKey: ['help-topics'], queryFn: api.listHelpTopics })
  const list = topics.data ?? []
  return <section className="studio-container studio-section help">
    <header className="help-intro">
      <h1>Помощь</h1>
      <p>Ответы на частые вопросы. Не нашли нужное — спросите помощника.</p>
      <button type="button" className="studio-btn" onClick={onAskAssistant}>Спросить помощника</button>
    </header>
    {topics.isError && <p className="help-error" role="alert">Не удалось загрузить вопросы справки.</p>}
    {topics.isLoading && <p className="help-status" role="status">Загружаем справку…</p>}
    <div className="help-topics">
      {list.map((topic) => <details key={topic.topic_id}><summary>{topic.question}</summary><p>{topic.answer}</p></details>)}
    </div>
    <Link className="help-link" to="/documents">Новая проверка →</Link>
  </section>
}
