import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { RUN_STATUS_LABELS } from '../api/labels'
import type { AnalysisRun, Document } from '../api/types'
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
  const documents = useQuery({ queryKey: ['documents'], queryFn: () => api.listDocuments() })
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

const creators = [
  'Киселев Егор Александрович',
  'Копылов Александр Андреевич',
  'Кудинов Павел Дмитриевич',
  'Столповский Максим Сергеевич',
]

function TeamCredits() {
  const wordmark = useRef<HTMLHeadingElement>(null)
  const [inView, setInView] = useState(false)
  const [paused, setPaused] = useState(false)

  useEffect(() => {
    if (window.location.hash === '#team') {
      document.getElementById('team')?.scrollIntoView()
    }
    if (!wordmark.current || !('IntersectionObserver' in window)) return
    let intersects = false
    const updateVisibility = () => setInView(intersects && !document.hidden)
    const observer = new IntersectionObserver(([entry]) => {
      intersects = entry.isIntersecting
      updateVisibility()
    })
    observer.observe(wordmark.current)
    document.addEventListener('visibilitychange', updateVisibility)
    return () => {
      observer.disconnect()
      document.removeEventListener('visibilitychange', updateVisibility)
    }
  }, [])

  return <section className="studio-container studio-team" id="team" aria-labelledby="team-name">
    <div className="studio-team-panel" data-in-view={inView} data-paused={paused}>
      <div className="studio-team-brand">
        <h2 className="studio-team-name" id="team-name" ref={wordmark} aria-label="Команда CLODEX" data-wordmark="CLODEX">
          <span>CLO</span><span>DEX</span>
        </h2>
      </div>
      <div className="studio-team-credits">
        <h3>Создатели проекта</h3>
        <ul role="list">{creators.map(name => <li key={name}>{name}</li>)}</ul>
      </div>
      <button className="studio-team-motion" type="button" onClick={() => setPaused(value => !value)}
        aria-label={paused ? 'Возобновить анимацию' : 'Приостановить анимацию'}>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
          strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d={paused ? 'M9 5l11 7-11 7z' : 'M9 6v12m6-12v12'} />
        </svg>
      </button>
    </div>
  </section>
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
  </section><TeamCredits /></div>
}
