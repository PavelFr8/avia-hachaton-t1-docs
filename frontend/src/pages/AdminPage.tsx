import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'

const dash = (value: number | null | undefined) => (value == null ? '—' : String(value))

export function AdminPage() {
  const metrics = useQuery({ queryKey: ['admin-metrics'], queryFn: api.getAdminMetrics })
  if (!metrics.data) return <p>Загрузка…</p>
  const quality = metrics.data.quality.find((report) => report.dataset === 'set_A')
  return (
    <section>
      <h1>Метрики</h1>
      <dl className="tiles">
        <dt>F1 на set_A</dt>
        <dd>{dash(quality?.overall.f1)}</dd>
        <dt>Точность цитат</dt>
        <dd>{dash(quality?.citation_exactness)}</dd>
        <dt>Вердикты с LLM и без совпали</dt>
        <dd>{quality?.verdict_invariance == null ? '—' : quality.verdict_invariance ? 'да' : 'нет'}</dd>
        <dt>Находки последнего запуска</dt>
        <dd>{dash(metrics.data.pipeline.last_run?.findings)}</dd>
        <dt>Вызовы LLM</dt>
        <dd>{dash(metrics.data.llm.calls)}</dd>
      </dl>
    </section>
  )
}
