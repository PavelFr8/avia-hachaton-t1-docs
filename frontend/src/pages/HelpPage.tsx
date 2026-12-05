import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import type { HelpTopic } from '../api/types'
import '../styles/help.css'

const sections = [
  { title: 'Загрузка и запуск', ids: ['formats', 'upload_documents', 'run_analysis', 'demo_set'] },
  { title: 'Расхождения и решения', ids: ['verdicts', 'contradiction_types', 'dashboard_review', 'decisions', 'selection_rules'] },
  { title: 'Отчёты и журнал', ids: ['export_report', 'draft_edition', 'history_journal'] },
  { title: 'ИИ и конфиденциальность', ids: ['source_untouched', 'llm_modes', 'help_privacy'] },
  { title: 'Метрики и ограничения', ids: ['metrics', 'limitations'] },
]

const knownIds = new Set(sections.flatMap(section => section.ids))

function groupTopics(topics: HelpTopic[]) {
  const groups = sections.map(({ title, ids }) => ({
    title,
    topics: topics.filter(topic => ids.includes(topic.topic_id)),
  }))
  return [...groups, {
    title: 'Другие вопросы',
    topics: topics.filter(topic => !knownIds.has(topic.topic_id)),
  }].filter(group => group.topics.length > 0)
}

function Chevron() {
  return <svg className="help-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="m6 9 6 6 6-6" />
  </svg>
}

/** Справка: вопросы и ответы. Свободные вопросы — помощнику в углу экрана. */
export function HelpPage({ onAskAssistant }: { onAskAssistant: () => void }) {
  const topics = useQuery({ queryKey: ['help-topics'], queryFn: api.listHelpTopics })
  const groups = groupTopics(topics.data ?? [])
  return <section className="studio-container studio-section help">
    <header className="help-intro">
      <h1>Помощь</h1>
      <button type="button" className="studio-btn" onClick={onAskAssistant}>Спросить помощника</button>
    </header>
    {topics.isError && <p className="help-error" role="alert">Не удалось загрузить вопросы справки.</p>}
    {topics.isLoading && <p className="help-status" role="status">Загружаем справку…</p>}
    {topics.isSuccess && groups.length === 0 && <p className="help-status">Вопросы справки пока недоступны.</p>}
    {groups.length > 0 && <div className="help-topics">
      {groups.map(group => <details className="help-group" name="help-sections" key={group.title}>
        <summary><span>{group.title}</span><Chevron /></summary>
        <div className="help-questions">
          {group.topics.map(topic => <details className="help-question" name="help-answers" key={topic.topic_id}>
            <summary><span>{topic.question}</span><Chevron /></summary>
            <p>{topic.answer}</p>
          </details>)}
        </div>
      </details>)}
    </div>}
    <Link className="help-link" to="/documents">Новая проверка →</Link>
  </section>
}
