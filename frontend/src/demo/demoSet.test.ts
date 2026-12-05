import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import { demoFiles, runDemo } from './demoSet'

afterEach(() => vi.restoreAllMocks())

it('demoFiles возвращает два текстовых файла демонстрационного набора', async () => {
  const files = demoFiles()
  expect(files.map(file => file.name)).toEqual(['demo1_normativ.txt', 'demo2_reglament.txt'])
  for (const file of files) {
    expect(file.type).toBe('text/plain')
    expect(file.size).toBeGreaterThan(0)
  }
})

it('runDemo анализирует ровно загруженные документы', async () => {
  const docs = [{ doc_id: 'DOC-101' }, { doc_id: 'DOC-102' }]
  const upload = vi.spyOn(api, 'uploadDocuments').mockResolvedValue(docs as never)
  const start = vi.spyOn(api, 'startAnalysis').mockResolvedValue({ run_id: 'RUN-1', status: 'queued' } as never)
  const run = await runDemo('off')
  expect((upload.mock.calls[0][0] as File[]).map(file => file.name)).toEqual(['demo1_normativ.txt', 'demo2_reglament.txt'])
  expect(start).toHaveBeenCalledWith({ llm_mode: 'off', doc_ids: ['DOC-101', 'DOC-102'] })
  expect(run.run_id).toBe('RUN-1')
})
