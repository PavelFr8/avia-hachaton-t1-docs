import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { FindingList } from '../components/FindingList'

export function FindingsPage() {
  const runs = useQuery({ queryKey: ['analyses'], queryFn: api.listAnalyses })
  const runId = runs.data?.[0]?.run_id
  const findings = useQuery({
    queryKey: ['findings', runId],
    queryFn: () => api.listFindings(runId as string),
    enabled: Boolean(runId),
  })
  if (runs.isLoading || findings.isLoading) return <p>Загрузка…</p>
  if (!runId) return <p>Анализ ещё не запускали.</p>
  return (
    <section>
      <h1>Находки · {runId}</h1>
      <FindingList findings={findings.data ?? []} />
    </section>
  )
}
