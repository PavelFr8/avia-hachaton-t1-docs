import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { RUN_STATUS_LABELS } from '../api/labels'
import type { AnalysisRun, Document } from '../api/types'
import heroImage from '../assets/studio/hero-document.webp'
import { PageFrame } from '../components/PageFrame'

const runUrl = (run: AnalysisRun) => '/findings?run=' + encodeURIComponent(run.run_id)
const byNewest = (a: AnalysisRun, b: AnalysisRun) => b.created_at.localeCompare(a.created_at) || b.run_id.localeCompare(a.run_id)
const dateTime = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Moscow' })

function namesFor(run: AnalysisRun, documents: Document[]) {
  return run.doc_ids.map(id => documents.find(d => d.doc_id === id)?.file_name ?? id)
}

export function RunList({ search = '', condensed = false, limit, onSelect }: {
  search?: string; condensed?: boolean; limit?: number; onSelect?: () => void
}) {
  const navigate = useNavigate()
  const runs = useQuery({ queryKey: ['analyses'], queryFn: api.listAnalyses })
  const documents = useQuery({ queryKey: ['documents'], queryFn: api.listDocuments })
  if (runs.isPending || documents.isPending) return <p role="status" className="erp-empty">Загружаем проверки…</p>
  if (runs.isError || documents.isError) return <p role="alert" className="erp-empty">Не удалось загрузить список проверок.</p>
  const query = search.trim().toLocaleLowerCase('ru')
  const rows = [...runs.data].sort(byNewest)
    .filter(r => [r.run_id, ...namesFor(r, documents.data)].join(' ').toLocaleLowerCase('ru').includes(query))
    .slice(0, limit)
  if (!rows.length) return <p className="erp-empty">{query ? 'По этому запросу проверок нет' : 'Проверок пока нет'}</p>
  function open(run: AnalysisRun) {
    onSelect?.()
    navigate(runUrl(run))
  }
  return <div className="erp-grid-wrap"><table className={'erp-grid erp-runs' + (condensed ? ' compact' : '')}>
    <caption className="rv-sr">Проверки</caption>
    <thead><tr><th>Проверка</th>{!condensed && <th className="erp-run-date">Дата</th>}<th>Документы</th><th>Статус</th></tr></thead>
    <tbody>{rows.map(run => <tr key={run.run_id} onClick={() => open(run)}>
      <td className="erp-run-id"><Link to={runUrl(run)} onClick={event => { event.stopPropagation(); onSelect?.() }}>{run.run_id}</Link></td>
      {!condensed && <td className="erp-run-date"><time dateTime={run.created_at}>{dateTime.format(new Date(run.created_at))}</time></td>}
      <td className="erp-run-docs">{namesFor(run, documents.data).join(', ')}</td>
      <td className="erp-run-status" data-status={run.status}>{RUN_STATUS_LABELS[run.status]}</td>
    </tr>)}</tbody>
  </table></div>
}

export function HistoryPage() {
  const [query, setQuery] = useState('')
  return <PageFrame title="Мои проверки" actions={<>
    <Link className="erp-btn erp-primary" to="/documents">＋ Новая проверка</Link>
    <label className="erp-filter erp-filter-inline">Поиск
      <input type="search" placeholder="Номер проверки или имя файла" aria-label="Поиск по проверкам и файлам" value={query} onChange={e => setQuery(e.target.value)} />
    </label>
  </>}>
    <div className="erp-list"><RunList search={query} /></div>
  </PageFrame>
}

const creators = [
  'Киселев Егор Александрович',
  'Копылов Александр Андреевич',
  'Кудинов Павел Дмитриевич',
  'Столповский Максим Сергеевич',
]

/** Подвал главной: «О программе» и авторы — одной строкой, без анимации. */
export function AboutFooter() {
  return <footer className="erp-about" id="team" aria-labelledby="about-title">
    <h2 id="about-title">О программе</h2>
    <p>Т1 · Сборщик правок. Команда CLODEX:</p>
    <ul role="list">{creators.map(name => <li key={name}>{name}</li>)}</ul>
    <Link to="/help">Помощь</Link>
  </footer>
}

export function HomePage() {
  const runs = useQuery({ queryKey: ['analyses'], queryFn: api.listAnalyses })
  const last = [...(runs.data ?? [])].sort(byNewest).find(r => r.status === 'done')
  return <div className="erp-home">
    <section className="erp-home-hero">
      <img src={heroImage} alt="" width="240" height="240" />
      <div>
        <h1>Проверка документов</h1>
        <p>Загрузите документы, найдите противоречия и согласуйте правки. Решение по каждой находке принимает эксперт.</p>
        <div className="erp-home-actions">
          <Link className="erp-btn erp-primary erp-btn-large" to="/documents">＋ Новая проверка</Link>
          {last && <Link className="erp-btn erp-btn-large" to={runUrl(last)}>Последняя проверка</Link>}
        </div>
      </div>
    </section>
    <section className="erp-home-runs" aria-labelledby="recent-title">
      <div className="erp-section-head"><h2 id="recent-title">Последние проверки</h2><Link to="/history">Все проверки</Link></div>
      <div className="erp-list"><RunList limit={8} /></div>
    </section>
  </div>
}
