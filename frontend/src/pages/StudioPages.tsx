import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { RUN_STATUS_LABELS, TYPE_LABELS, VERDICT_LABELS } from '../api/labels'
import type { AnalysisRun, Claim, Document, Finding } from '../api/types'
import heroImage from '../assets/studio/hero-document.webp'

const runUrl = (run: AnalysisRun) => '/findings?run=' + encodeURIComponent(run.run_id)
const byNewest = (a: AnalysisRun, b: AnalysisRun) => b.created_at.localeCompare(a.created_at) || b.run_id.localeCompare(a.run_id)
const dateTime = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Moscow' })

function namesFor(run: AnalysisRun, documents: Document[]) {
  return run.doc_ids.map(id => documents.find(d => d.doc_id === id)?.file_name ?? id)
}

export function RunList({ search = '', condensed = false, onSelect }: {
  search?: string; condensed?: boolean; onSelect?: () => void
}) {
  const runs = useQuery({ queryKey: ['analyses'], queryFn: api.listAnalyses })
  const documents = useQuery({ queryKey: ['documents'], queryFn: api.listDocuments })
  if (runs.isPending || documents.isPending) return <p role="status">Загружаем проверки…</p>
  if (runs.isError || documents.isError) return <p role="alert">Не удалось загрузить список проверок.</p>
  const query = search.trim().toLocaleLowerCase('ru')
  const rows = [...runs.data].sort(byNewest).filter(r => [r.run_id, ...namesFor(r, documents.data)].join(' ').toLocaleLowerCase('ru').includes(query))
  if (!rows.length) return <p className="studio-empty">{query ? 'По этому запросу проверок нет' : 'Проверок пока нет'}</p>
  return <ul className={'studio-run-list' + (condensed ? ' compact' : '')}>
    {rows.map(run => <li key={run.run_id}><Link to={runUrl(run)} onClick={onSelect}>
      <span className="studio-run-docs"><strong>{run.run_id}</strong><small>{namesFor(run, documents.data).join(' · ')}</small></span>
      <span className="studio-run-meta"><time dateTime={run.created_at}>{dateTime.format(new Date(run.created_at))}</time>
        <span className="studio-pill">{RUN_STATUS_LABELS[run.status]}</span><span aria-hidden="true">→</span>
      </span>
    </Link></li>)}
  </ul>
}

export function HistoryPage() {
  const [query, setQuery] = useState('')
  return <section className="studio-container studio-section">
    <div className="studio-heading"><h1>Мои проверки</h1><Link className="studio-btn primary" to="/documents">＋ Новая проверка</Link></div>
    <input className="studio-input" placeholder="Поиск по проверкам и файлам" aria-label="Поиск по проверкам и файлам" value={query} onChange={e => setQuery(e.target.value)} />
    <RunList search={query} />
  </section>
}

function EvidencePreview({ claim, document }: { claim: Claim; document?: Document }) {
  const raw = claim.value?.raw
  const i = raw ? claim.span.quote.indexOf(raw) : -1
  return <div className="studio-evidence">
    <strong>{document?.file_name ?? claim.doc_id}</strong><small>Пункт {claim.span.clause}</small>
    {raw && <b>{raw}</b>}
    <p>{raw && i >= 0 ? <>{claim.span.quote.slice(0, i)}<mark>{raw}</mark>{claim.span.quote.slice(i + raw.length)}</> : claim.span.quote}</p>
  </div>
}

function RecentComparison({ run }: { run: AnalysisRun }) {
  const findings = useQuery({ queryKey: ['findings', run.run_id, {}], queryFn: () => api.listFindings(run.run_id) })
  const documents = useQuery({ queryKey: ['documents'], queryFn: api.listDocuments })
  const [active, setActive] = useState<string>()
  if (!findings.data?.length) return null
  const examples: Finding[] = []
  for (const f of findings.data) {
    if (!examples.some(e => e.type === f.type)) examples.push(f)
    if (examples.length === 3) break
  }
  const f = examples.find(e => e.finding_id === active) ?? examples[0]
  return <section className="studio-container studio-examples">
    <h2>Пример сравнения</h2>
    <div className="studio-example-box"><div className="studio-example-tabs">
      <div>{examples.map(e => <button key={e.finding_id} type="button" aria-pressed={e === f} onClick={() => setActive(e.finding_id)}>{TYPE_LABELS[e.type]}</button>)}</div>
      <small>{run.run_id}</small>
    </div><div className="studio-evidence-pair">{[f.claim_a, f.claim_b].map(c => <EvidencePreview key={c.claim_id} claim={c} document={documents.data?.find(d => d.doc_id === c.doc_id)} />)}</div>
    <div className="studio-example-foot"><strong>{VERDICT_LABELS[f.verdict]}</strong><Link className="studio-btn" to={runUrl(run) + '&finding=' + encodeURIComponent(f.finding_id)}>Разобрать</Link></div>
    </div></section>
}

export function HomePage() {
  const runs = useQuery({ queryKey: ['analyses'], queryFn: api.listAnalyses })
  const last = [...(runs.data ?? [])].sort(byNewest).find(r => r.status === 'done')
  return <div className="studio-home"><section className="studio-hero">
    <div className="studio-container studio-hero-grid"><div className="studio-hero-copy">
      <h1>Проверка <span>документов</span></h1>
      <p>Найдите расхождения и согласуйте правки.</p>
      <div className="studio-hero-actions"><Link className="studio-btn primary" to="/documents"><span aria-hidden="true">＋</span>Новая проверка</Link>
        {last && <Link className="studio-btn" to={runUrl(last)}>Последняя проверка</Link>}
      </div>
    </div><img className="studio-hero-img" src={heroImage} alt="" width="540" height="540" /></div>
  </section>{last && <RecentComparison key={last.run_id} run={last} />}</div>
}

export function HelpPage() {
  return <section className="studio-container studio-section studio-help"><h1>Помощь</h1>
    <details open><summary>Как запустить проверку?</summary><p>Откройте «Новую проверку», добавьте файлы TXT, DOCX, XLSX или PDF с текстовым слоем и выберите документы для сравнения. Загрузите открытые или синтетические материалы без персональных данных.</p><Link to="/documents">Новая проверка →</Link></details>
    <details><summary>Что означает результат?</summary><p>Откройте находку и сравните цитаты. В основании решения указаны применённое правило и условия. Если данных не хватает, решение остаётся за экспертом.</p></details>
    <details><summary>Как согласовать правку?</summary><p>В карточке можно принять предложение, отредактировать его или отклонить. Решение попадает в отчёт. Исходные документы сохраняют свой текст.</p></details>
    <details><summary>Где найти результаты?</summary><p>Откройте запуск в разделе «Мои проверки». На странице результатов доступен экспорт в JSON, HTML и DOCX. Выгрузите отчёт до перезапуска сервера: история текущей версии хранится в памяти.</p><Link to="/history">Мои проверки →</Link></details>
  </section>
}
