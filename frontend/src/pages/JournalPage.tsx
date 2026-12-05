import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { DECISION_LABELS } from '../api/labels'

function formatTime(value: string): string {
  return new Date(value).toLocaleString('ru-RU', { dateStyle: 'short', timeStyle: 'short' })
}

export function JournalPage() {
  const decisions = useQuery({ queryKey: ['decisions'], queryFn: () => api.listDecisions() })
  const rows = [...(decisions.data ?? [])].reverse()

  return (
    <section className="journal studio-container studio-section">
      <header className="page-header">
        <div>
          <h1>Журнал решений</h1>
          <p className="muted">Кто, когда и что решил по находке; исходное предложение и итоговый текст.</p>
        </div>
      </header>
      {decisions.isPending && <p role="status">Загружаем журнал…</p>}
      {decisions.error && <p role="alert">Не удалось загрузить журнал. {decisions.error.message}</p>}
      {decisions.data && rows.length === 0 && (
        <p className="empty">Решений пока нет. Примите, отклоните или измените правку в карточке находки.</p>
      )}
      {rows.length > 0 && (
        <div className="journal-scroll"><table className="table journal__table">
          <thead>
            <tr>
              <th>Когда</th>
              <th>Запуск</th>
              <th>Находка</th>
              <th>Решение</th>
              <th>Кто</th>
              <th>Было</th>
              <th>Стало</th>
              <th>Комментарий</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((decision) => (
              <tr key={decision.decision_id} data-action={decision.action}>
                <td data-label="Когда">{formatTime(decision.at)}</td>
                <td data-label="Запуск" className="mono">{decision.run_id}</td>
                <td data-label="Находка">
                  <Link
                    className="mono"
                    to={`/findings?run=${encodeURIComponent(decision.run_id)}&finding=${encodeURIComponent(decision.finding_id)}`}
                  >
                    {decision.finding_id}
                  </Link>
                </td>
                <td data-label="Решение" className="journal__action">{DECISION_LABELS[decision.action]}</td>
                <td data-label="Кто">{decision.user}</td>
                <td data-label="Было" className="journal__text">{decision.original_text ?? '—'}</td>
                <td data-label="Стало" className="journal__text">
                  {decision.action === 'edit' ? decision.final_text : decision.action === 'accept' ? decision.original_text ?? '—' : '—'}
                </td>
                <td data-label="Комментарий">{decision.comment ?? '—'}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </section>
  )
}
