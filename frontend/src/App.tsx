import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { useMocks } from './api/client'
import { HelpChat } from './components/HelpChat'
import { AdminPage } from './pages/AdminPage'
import { DocumentsPage } from './pages/DocumentsPage'
import { FindingsPage } from './pages/FindingsPage'
import { JournalPage } from './pages/JournalPage'
import { HelpPage } from './pages/HelpPage'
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

const sections = [['/', 'Главная'], ['/history', 'Мои проверки'], ['/journal', 'Журнал'], ['/help', 'Помощь'], ['/admin', 'Метрики']] as const

function Header() {
  const { pathname } = useLocation()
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
  const links = sections.map(([to, label]) => <NavLink key={to} to={to} end onClick={() => setMenu(false)}>{label}</NavLink>)
  return <header className="studio-header">
    <a className="studio-skip" href="#main-content">Перейти к содержимому</a>
    <div className="studio-container studio-header-inner">
      <Link to="/" className="studio-brand" onClick={() => setMenu(false)} aria-label="Сборщик правок Т1 — главная"><img src={logo} alt="Т1" /><i aria-hidden="true" /><span>Сборщик правок</span></Link>
      <nav className="studio-nav" aria-label="Основная навигация">{links}</nav>
      <div className="studio-header-actions">
        <button type="button" className="studio-search" onClick={() => { setMenu(false); setSearch(true) }} aria-label="Поиск по проверкам">
          <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true"><circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4.5 4.5"/></svg><span>Поиск</span><kbd>{isApple ? '⌘' : 'Ctrl'} K</kbd>
        </button>
        {!['/', '/documents'].includes(pathname) && <Link className="studio-btn studio-header-new" to="/documents">＋ Новая проверка</Link>}
        <button type="button" aria-label={menu ? 'Закрыть меню' : 'Открыть меню'} aria-expanded={menu} aria-controls="studio-menu" className="studio-icon-btn studio-menu-btn" onClick={() => setMenu(v => !v)}>{menu ? '×' : '☰'}</button>
      </div>
    </div>
    {menu && <nav className="studio-mobile-nav" id="studio-menu" aria-label="Мобильная навигация">{links}<Link to="/documents" onClick={() => setMenu(false)}>Новая проверка</Link></nav>}
    {search && <SearchDialog close={() => setSearch(false)} />}
  </header>
}

export function App() {
  const { pathname } = useLocation()
  const [assistantOpen, setAssistantOpen] = useState(false)
  const home = pathname === '/'
  return <>
    <Header key={pathname} />
    {useMocks && <p className="studio-demo-label">Деморежим</p>}
    <main id="main-content" tabIndex={-1} className={home ? 'studio-main studio-main-home' : 'studio-main'}>
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route path="/documents" element={<DocumentsPage />} />
        <Route path="/findings" element={<FindingsPage />} />
        <Route path="/journal" element={<JournalPage />} />
        <Route path="/admin" element={<AdminPage />} />
        <Route path="/history" element={<HistoryPage />} />
        <Route path="/help" element={<HelpPage onAskAssistant={() => setAssistantOpen(true)} />} />
        <Route path="*" element={<section className="studio-container studio-section"><h1>Страница не найдена</h1><Link to="/">На главную</Link></section>} />
      </Routes>
    </main>
    {home && <footer className="studio-footer"><div className="studio-container"><span>Т1 · Сборщик правок</span><Link to="/help">Помощь</Link></div></footer>}
    <HelpChat open={assistantOpen} onOpenChange={setAssistantOpen} />
  </>
}
