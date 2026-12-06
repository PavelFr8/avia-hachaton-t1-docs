import { afterEach, expect, it, vi } from 'vitest'

afterEach(() => {
  localStorage.clear()
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
  vi.resetModules()
})

it('демо 12/24 ссылается на точные строки и помнит подтверждение после перезагрузки', async () => {
  vi.stubEnv('VITE_USE_MOCKS', 'true')
  const fetchSpy = vi.fn()
  vi.stubGlobal('fetch', fetchSpy)
  const { api } = await import('./client')
  const run = await api.startAnalysis({ llm_mode: 'off' })
  expect(run.run_id).toBe('RUN-0002')
  const [finding] = await api.listFindings(run.run_id)
  expect(finding.decision).toBeNull()
  expect(finding.claim_a.value?.high).toBe(12)
  expect(finding.claim_b.value?.high).toBe(24)
  const docs = await api.listDocuments()
  for (const [claim, file, clause] of [
    [finding.claim_a, 'september.txt', '4.2.1'],
    [finding.claim_b, 'october.txt', '7.1.1'],
  ] as const) {
    expect(docs.find((doc) => doc.doc_id === claim.doc_id)?.file_name).toBe(file)
    const source = await api.getDocumentText(claim.doc_id)
    expect(source.source_text.slice(claim.span.start, claim.span.end)).toBe(claim.span.quote)
    expect(claim.span.clause).toBe(clause)
  }
  expect((await api.getDocumentText('DOC-001')).source_text).toContain('НТО-01')
  const decision = await api.decide(run.run_id, finding.finding_id, { action: 'reject', user: 'expert' })
  expect(decision.original_text).toBe(finding.proposal?.text)
  const metrics = await api.getAdminMetrics(run.run_id)
  expect(metrics.run_id).toBe(run.run_id)
  expect(metrics.pipeline.findings_by_verdict).toEqual({ conflict: 1 })
  expect(metrics.decisions.rejected).toBe(1)
  expect((await api.getAdminMetrics('RUN-0001')).decisions.rejected).toBe(0)
  await expect(api.getAdminMetrics('RUN-unknown')).rejects.toThrow()
  vi.resetModules()
  const restored = await import('./client')
  expect((await restored.api.listFindings(run.run_id))[0].decision).toEqual(decision)
  expect((await restored.api.listFindings('RUN-0001'))).toHaveLength(15)
  expect(fetchSpy).not.toHaveBeenCalled()
})

it('рабочий режим получает текст, находки и подтверждение через API', async () => {
  vi.stubEnv('VITE_USE_MOCKS', 'false')
  const fetchSpy = vi.fn().mockResolvedValue({ ok: true, json: async () => ({}) })
  vi.stubGlobal('fetch', fetchSpy)
  const { api } = await import('./client')
  await api.getDocumentText('DOC-125')
  await api.listFindings('RUN-8401')
  await api.decide('RUN-8401', 'FND-0010', { action: 'accept', user: 'expert' })
  await api.getAdminMetrics('RUN-8401')
  expect(fetchSpy.mock.calls.map(([url]) => url)).toEqual([
    '/api/documents/DOC-125/text', '/api/analyses/RUN-8401/findings?', '/api/analyses/RUN-8401/findings/FND-0010/decisions',
    '/api/admin/metrics?run_id=RUN-8401',
  ])
  expect(fetchSpy.mock.calls[2][1]).toMatchObject({
    method: 'POST', body: JSON.stringify({ action: 'accept', user: 'expert' }),
  })
})
