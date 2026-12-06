import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { useMocks } from './api/client'
import { HelpChat } from './components/HelpChat'
import { AdminPage } from './pages/AdminPage'
import { DocumentsPage } from './pages/DocumentsPage'
import { FindingsPage } from './pages/FindingsPage'
import { JournalPage } from './pages/JournalPage'
import { HelpPage } from './pages/HelpPage'
import { ScenariosPage } from './pages/ScenariosPage'
import { HistoryPage, HomePage, RunList } from './pages/StudioPages'
import logo from './assets/studio/t1-logo.png'

function SearchDialog({ close }: { close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  const [query, setQuery] = useState('')
  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => dialog?.close()
  }, [])
  return <dialog ref={ref} className="studio-dialog" aria-label="Поиск по проверкам" onCancel={close}
    onClick={event => { if (event.target === ref.current) close() }}>
    <div className="studio-dialog-inner"><div className="studio-dialog-title"><h2>Поиск по проверкам</h2>
      <button type="button" className="studio-icon-btn" onClick={close} aria-label="Закрыть поиск">×</button></div>
      <input autoFocus className="studio-input" placeholder="Номер проверки или имя файла" aria-label="Номер проверки или имя файла"
        value={query} onChange={event => setQuery(event.target.value)} />
      <RunList search={query} condensed onSelect={close} /></div>
  </dialog>
}

type Section = { to: string; label: string; icon: string }

// Иконки — контуры 24×24, как в учётных системах: одна линия, без заливки.
const sections: Section[] = [
  { to: '/', label: 'Главная', icon: 'M3 11.5 12 4l9 7.5M5.5 9.5V20h13V9.5' },
  { to: '/documents', label: 'Новая проверка', icon: 'M6 3h8l4 4v14H6zM14 3v4h4M12 11v6M9 14h6' },
  { to: '/scenarios', label: 'Тестовые прогоны', icon: 'M6 4h12v16H6zM9 10l2 2 4-4M9 16h6' },
  { to: '/history', label: 'Мои проверки', icon: 'M4 5h16M4 10h16M4 15h16M4 20h10' },
  { to: '/findings', label: 'Результаты', icon: 'M4 4h16v16H4zM4 9h16M4 14h16M10 4v16' },
  { to: '/journal', label: 'Журнал решений', icon: 'M6 3h12v18H6zM9 8h6M9 12h6M9 16h4' },
  { to: '/admin', label: 'Метрики', icon: 'M4 20V10M10 20V4M16 20v-7M22 20H2' },
  { to: '/help', label: 'Помощь', icon: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6M12 17h.01' },
]

function SectionIcon({ path }: { path: string }) {
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={path} /></svg>
}

function SectionLinks({ onNavigate }: { onNavigate?: () => void }) {
  const { search } = useLocation()
  const run = new URLSearchParams(search).get('run')
  return <>{sections.map(section => <NavLink key={section.to}
    to={run && ['/admin', '/findings', '/help'].includes(section.to) ? section.to + '?run=' + encodeURIComponent(run) : section.to}
    end={section.to === '/'} onClick={onNavigate}>
    <SectionIcon path={section.icon} /><span>{section.label}</span>
  </NavLink>)}</>
}

function Header() {
  const [search, setSearch] = useState(false)
  const [menu, setMenu] = useState(false)
  const isApple = /Mac|iPhone|iPad/.test(navigator.platform)
  useEffect(() => {
    function keyboard(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setSearch(open => !open)
        setMenu(false)
      }
      if (event.key === 'Escape') setMenu(false)
    }
    window.addEventListener('keydown', keyboard)
    return () => window.removeEventListener('keydown', keyboard)
  }, [])
  return <header className="erp-header">
    <a className="studio-skip" href="#main-content">Перейти к содержимому</a>
    <button type="button" aria-label={menu ? 'Закрыть меню' : 'Открыть меню'} aria-expanded={menu} aria-controls="erp-menu"
      className="erp-menu-btn" onClick={() => setMenu(value => !value)}>{menu ? '×' : '☰'}</button>
    <Link to="/" className="erp-brand" onClick={() => setMenu(false)} aria-label="Сборщик правок Т1 — главная">
      <img src={logo} alt="Т1" /><span>Сборщик правок</span>
    </Link>
    <button type="button" className="erp-search" onClick={() => { setMenu(false); setSearch(true) }} aria-label="Поиск по проверкам">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4.5 4.5"/></svg>
      <span>Поиск проверок</span><kbd>{isApple ? '⌘' : 'Ctrl'}+K</kbd>
    </button>
    {menu && <nav className="erp-mobile-nav" id="erp-menu" aria-label="Мобильная навигация"><SectionLinks onNavigate={() => setMenu(false)} /></nav>}
    {search && <SearchDialog close={() => setSearch(false)} />}
  </header>
}

export function App() {
  const { pathname, search } = useLocation()
  const params = new URLSearchParams(search)
  const runId = params.get('run') || undefined
  const findingId = pathname === '/findings' && runId ? params.get('finding') || undefined : undefined
  const [assistantOpen, setAssistantOpen] = useState(false)
  return <div className="erp-app">
    <Header key={pathname} />
    <nav className="erp-sidebar" aria-label="Основная навигация"><SectionLinks /></nav>
    <main id="main-content" tabIndex={-1} className="studio-main">
      {useMocks && <p className="studio-demo-label">Деморежим</p>}
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route path="/documents" element={<DocumentsPage />} />
        <Route path="/findings" element={<FindingsPage />} />
        <Route path="/journal" element={<JournalPage />} />
        <Route path="/admin" element={<AdminPage />} />
        <Route path="/history" element={<HistoryPage />} />
        <Route path="/scenarios" element={<ScenariosPage />} />
        <Route path="/help" element={<HelpPage onAskAssistant={() => setAssistantOpen(true)} />} />
        <Route path="*" element={<section className="erp-form"><div className="erp-titlebar"><h1>Страница не найдена</h1></div><div className="erp-body"><Link to="/">На главную</Link></div></section>} />
      </Routes>
    </main>
    <HelpChat key={runId ?? ''} runId={runId} findingId={findingId} open={assistantOpen} onOpenChange={setAssistantOpen} />
  </div>
}
