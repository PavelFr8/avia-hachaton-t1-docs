import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import type { AnalysisRun } from '../api/types'

function selectRun(runs: AnalysisRun[], requested: string | null) {
  if (requested) return runs.find(run => run.run_id === requested)
  return runs.reduce<AnalysisRun | undefined>((latest, run) =>
    !latest || Date.parse(run.created_at) > Date.parse(latest.created_at) ? run : latest, undefined)
}

export function useSelectedRun(pollActive = false) {
  const { search, hash } = useLocation()
  const navigate = useNavigate()
  const requested = new URLSearchParams(search).get('run')
  const runs = useQuery({
    queryKey: ['analyses'], queryFn: api.listAnalyses,
    refetchInterval: query => {
      if (!pollActive) return false
      const status = selectRun(query.state.data ?? [], requested)?.status
      return status === 'queued' || status === 'running' ? 1000 : false
    },
  })
  const selectedRun = selectRun(runs.data ?? [], requested)
  const runId = requested || selectedRun?.run_id

  useEffect(() => {
    if (requested || !runId) return
    const params = new URLSearchParams(search)
    params.set('run', runId)
    void navigate({ search: params.toString(), hash }, { replace: true })
  }, [requested, runId, search, hash, navigate])

  return { runs, runId, selectedRun }
}
