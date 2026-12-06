import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'

export function useServerLlmMode() {
  const client = useQueryClient()
  const options = { queryKey: ['health'], queryFn: api.getHealth }
  const health = useQuery(options)
  return {
    mode: health.data?.llm_mode,
    loadMode: async () => (await client.fetchQuery(options)).llm_mode,
  }
}
