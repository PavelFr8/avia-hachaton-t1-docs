import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import './WorkspacePages.css'

const percent = (value: number | null) =>
  value == null ? '—' : value.toLocaleString('ru-RU', { style: 'percent', maximumFractionDigits: 1 })

export function AdminPage() {
  const metrics = useQuery({ queryKey: ['admin-metrics'], queryFn: api.getAdminMetrics })
  const data = metrics.data
  const last = data?.pipeline.last_run
  return (
    <section className="corpus-ui-page corpus-ui-metrics">
      <Link to="/history" className="corpus-ui-back">Мои проверки</Link>
      <header className="corpus-ui-heading">
        <h1>Метрики</h1>
        {data?.run_id && <Link className="corpus-ui-btn corpus-ui-secondary" to={`/findings?run=${encodeURIComponent(data.run_id)}`}>Открыть результаты {data.run_id}</Link>}
      </header>
      {metrics.isPending && <p role="status">Загружаем метрики…</p>}
      {metrics.error && <div className="corpus-ui-feedback" role="alert">
        <p>Не удалось загрузить метрики. {metrics.error.message}</p>
        <button className="corpus-ui-link" type="button" onClick={() => metrics.refetch()}>Повторить</button>
      </div>}
      {data && <>
        <section className="corpus-ui-panel corpus-ui-metrics-panel">
          <div className="corpus-ui-panel-head"><h2>Последняя проверка</h2>{data.run_id && <span className="corpus-ui-meta">{data.run_id}</span>}</div>
          {last ? <dl className="corpus-ui-stats">
            <div><dt>Документы</dt><dd>{last.documents}</dd></div>
            <div><dt>Утверждения</dt><dd>{last.claims}</dd></div>
            <div><dt>Находки</dt><dd>{last.findings}</dd></div>
          </dl> : <p className="corpus-ui-empty">Данных завершённой проверки пока нет.</p>}
        </section>

        <div className="corpus-ui-metrics-pair">
          <section className="corpus-ui-panel corpus-ui-metrics-panel">
            <div className="corpus-ui-panel-head"><h2>Решения эксперта</h2></div>
            <dl className="corpus-ui-data-rows">
              <div><dt>Принято</dt><dd>{data.decisions.accepted}</dd></div>
              <div><dt>Изменено</dt><dd>{data.decisions.edited}</dd></div>
              <div><dt>Отклонено</dt><dd>{data.decisions.rejected}</dd></div>
            </dl>
          </section>
          <section className="corpus-ui-panel corpus-ui-metrics-panel">
            <div className="corpus-ui-panel-head"><h2>LLM за все проверки</h2></div>
            <dl className="corpus-ui-data-rows">
              <div><dt>Вызовы</dt><dd>{data.llm.calls}</dd></div>
              <div><dt>Ошибки</dt><dd>{data.llm.failures}</dd></div>
              <div><dt>Медиана времени ответа</dt><dd>{data.llm.latency_ms_p50 == null ? '—' : `${(data.llm.latency_ms_p50 / 1000).toLocaleString('ru-RU')} с`}</dd></div>
            </dl>
          </section>
        </div>

        <section className="corpus-ui-panel corpus-ui-metrics-panel">
          <div className="corpus-ui-panel-head"><h2>Качество на размеченных данных</h2></div>
          {data.quality.length === 0 && <p className="corpus-ui-empty">Оценка на размеченных данных ещё не выполнена.</p>}
          {data.quality.map(report => (
            <div key={report.dataset} className="corpus-ui-quality-row">
              <h3>{report.dataset}</h3>
              <dl className="corpus-ui-quality-values">
                <div><dt>Точность</dt><dd>{percent(report.overall.precision)}</dd></div>
                <div><dt>Полнота</dt><dd>{percent(report.overall.recall)}</dd></div>
                <div><dt>F1</dt><dd>{percent(report.overall.f1)}</dd></div>
                <div><dt>Точные цитаты</dt><dd>{percent(report.citation_exactness)}</dd></div>
                <div><dt>Вердикты с LLM и без совпали</dt><dd>{report.verdict_invariance == null ? '—' : report.verdict_invariance ? 'Да' : 'Нет'}</dd></div>
              </dl>
            </div>
          ))}
        </section>
      </>}
    </section>
  )
}
