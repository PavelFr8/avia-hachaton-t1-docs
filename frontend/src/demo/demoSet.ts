import { api } from '../api/client'
import type { AnalysisRequest, AnalysisRun } from '../api/types'

const demoTexts = import.meta.glob<string>('../../../corpus/synthetic/demo/demo*.txt', {
  import: 'default', query: '?raw', eager: true,
})

export function demoFiles(): File[] {
  return Object.entries(demoTexts)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([path, text]) => new File([text], path.split('/').pop()!, { type: 'text/plain' }))
}

export async function runDemo(llmMode: AnalysisRequest['llm_mode']): Promise<AnalysisRun> {
  const uploaded = await api.uploadDocuments(demoFiles())
  return api.startAnalysis({ llm_mode: llmMode, doc_ids: uploaded.map(doc => doc.doc_id) })
}
