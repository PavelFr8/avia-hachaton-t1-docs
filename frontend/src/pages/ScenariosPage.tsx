import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { api, useMocks } from '../api/client'
import { analysisFailureText } from '../api/labels'
import { PageFrame } from '../components/PageFrame'
import { demoFiles } from '../demo/demoSet'
import { useServerLlmMode } from './useServerLlmMode'
import './ScenariosPage.css'

const texts = import.meta.glob<string>([
  '../../../corpus/synthetic/set_A/*.txt',
  '../../../corpus/synthetic/set_B/*.txt',
  '../../../corpus/real/transcripts/*.txt',
], { import: 'default', query: '?raw' })

function filesIn(folder: string) {
  return Object.entries(texts).filter(([path]) => path.includes('/' + folder + '/'))
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([path, read]) => {
      const name = path.split('/').at(-1)!
      return { name, load: async () => new File([await read()], name, { type: 'text/plain' }) }
    })
}

const scenarios = [
  {
    id: 'quick', title: 'Нормы и регламент обслуживания шасси RRJ-95',
    description: 'Сравните допустимые зазоры, массу деталей и сроки осмотра. Проверьте, как система распознаёт совпадение после пересчёта дюймов в миллиметры.',
    source: 'Синтетические документы', files: demoFiles().map(file => ({ name: file.name, load: async () => file })),
  },
  {
    id: 'rrj', title: 'Стандарты обслуживания гидросистемы',
    description: 'Сопоставьте норматив, две редакции стандарта и регламенты обслуживания. Проверьте, какую редакцию и требования система применяет к каждой модификации.',
    source: 'Синтетические документы', files: filesIn('set_A'),
  },
  {
    id: 'chassis', title: 'Допуски шасси и ресурс редуктора',
    description: 'Сравните допуски шасси, ресурс редуктора и регламенты ремонта. В документах одни и те же требования сформулированы по-разному.',
    source: 'Синтетические документы', files: filesIn('set_B'),
  },
  {
    id: 'directives', title: 'Директивы лётной годности RRJ-95 и «Ансат»',
    description: 'Сверьте выписки из открытых директив Росавиации. Обратите внимание на применимость требований, ссылки и отмену прежних директив.',
    source: 'Выписки из открытых документов', files: filesIn('transcripts'),
  },
].filter(item => item.files.length >= 2)

export function ScenariosPage() {
  const [params, setParams] = useSearchParams()
  const client = useQueryClient()
  const server = useServerLlmMode()
  const selected = scenarios.find(item => item.id === params.get('scenario'))
  const scenario = selected ?? scenarios[0]
  const files = scenario?.files ?? []
  const runId = selected ? params.get('run') : null
  const run = useQuery({
    queryKey: ['analysis', runId],
    queryFn: () => api.getAnalysis(runId!),
    enabled: Boolean(runId) && !useMocks,
    refetchInterval: ({ state }) =>
      state.status === 'error' || state.data?.status === 'done' || state.data?.status === 'failed' ? false : 1000,
  })
  const start = useMutation({
    mutationFn: async () => {
      if (files.length < 2) throw new Error('В комплекте не хватает файлов.')
      const uploaded = await api.uploadDocuments(await Promise.all(files.map(file => file.load())))
      const docIds = [...new Set(uploaded.map(doc => doc.doc_id))]
      if (docIds.length !== files.length) throw new Error('Загружены не все документы сценария.')
      return api.startAnalysis({ llm_mode: await server.loadMode(), doc_ids: docIds })
    },
    onSettled: () => { void client.invalidateQueries({ queryKey: ['documents'] }) },
    onSuccess: result => {
      client.setQueryData(['analysis', result.run_id], result)
      void client.invalidateQueries({ queryKey: ['analyses'] })
    },
  })
  const status = run.data?.status
  const tracking = Boolean(runId) && !useMocks && status !== 'done' && status !== 'failed'
  const running = start.isPending || (tracking && !run.isError)
  if (!scenario) return <PageFrame title="Тестовые прогоны"><p>Комплекты документов недоступны.</p></PageFrame>
  const resultQuery = new URLSearchParams({ run: runId ?? '', scenario: scenario.id })
  const conflicts = run.data?.findings_by_verdict?.conflict ?? 0
  const resultCount = Object.values(run.data?.findings_by_verdict ?? {}).reduce((sum, count) => sum + count, 0)

  return <PageFrame title="Тестовые прогоны" className="scenarios-page">
    <p className="scenarios-intro">Готовые авиационные комплекты можно проверить без загрузки своих файлов.</p>
    <div className="scenarios-layout">
      <fieldset className="scenarios-list" disabled={running}>
        <legend>Комплекты документов</legend>
        {scenarios.map(item => <label key={item.id} className="scenarios-option">
          <input type="radio" name="scenario" checked={scenario.id === item.id} onChange={() => {
            start.reset()
            setParams({ scenario: item.id })
          }} />
          <span>{item.title}<small>Документов: {item.files.length} · TXT</small></span>
        </label>)}
      </fieldset>
      <section className="scenarios-detail" aria-labelledby="scenario-title">
        <header className="scenarios-detail-header">
          <h2 id="scenario-title">{scenario.title}</h2>
          <p>{scenario.description}</p>
        </header>
        <p className="scenarios-meta">{scenario.source}
          {run.data ? ` · LLM в этом прогоне · ${run.data.llm_mode}` : server.mode && ` · LLM на сервере · ${server.mode}`}
        </p>
        <div className="scenarios-actions">
          {status === 'done' && !run.isError && <Link className="erp-btn erp-primary" to={'/findings?' + resultQuery}>Открыть результаты</Link>}
          {!useMocks && <button className={'erp-btn' + (status === 'done' ? '' : ' erp-primary')}
            disabled={running || tracking} type="button" onClick={() => start.mutate(undefined, {
              onSuccess: result => setParams({ scenario: scenario.id, run: result.run_id }, { replace: true }),
            })}>{status === 'done' ? 'Запустить ещё раз' : 'Запустить сценарий'}</button>}
        </div>
        {useMocks && <p>Для запуска сценариев подключите сервер. <Link to="/findings">Открыть пример результатов</Link></p>}
        {running && <p role="status">{start.isPending ? 'Загружаем документы и запускаем проверку…' : 'Идёт проверка документов…'}</p>}
        {status === 'done' && !run.isError && <div className="scenarios-result" role="status">
          <strong>Проверка завершена</strong>
          <span>{runId}{run.data?.findings_by_verdict && ` · Находок: ${resultCount} · Противоречий: ${conflicts}`}</span>
        </div>}
        {start.error && <p role="alert">Не удалось запустить сценарий. {start.error.message}</p>}
        {status === 'failed' && <p role="alert">{analysisFailureText(run.data?.error)}</p>}
        {run.isError && <div role="alert">
          <p>Не удалось получить статус проверки.</p>
          <button type="button" className="erp-btn" onClick={() => void run.refetch()}>Проверить статус</button>
          <button type="button" className="erp-btn" onClick={() => setParams({ scenario: scenario.id })}>Подготовить новый прогон</button>
        </div>}
        <details className="scenarios-files">
          <summary>Документы комплекта <span>{files.length}</span></summary>
          <ul>{files.map(file => <li key={file.name}>{file.name}</li>)}</ul>
        </details>
      </section>
    </div>
  </PageFrame>
}
