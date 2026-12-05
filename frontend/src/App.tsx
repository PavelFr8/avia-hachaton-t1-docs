import { NavLink, Navigate, Route, Routes } from 'react-router-dom'
import { useMocks } from './api/client'
import { AdminPage } from './pages/AdminPage'
import { DocumentsPage } from './pages/DocumentsPage'
import { FindingsPage } from './pages/FindingsPage'
import { JournalPage } from './pages/JournalPage'

export function App() {
  return (
    <>
      <nav className="nav" aria-label="Основная навигация">
        <NavLink className="wordmark" to="/"><i aria-hidden="true" />Сборщик правок</NavLink>
        <NavLink to="/documents">Документы</NavLink>
        <NavLink to="/findings">Проверка</NavLink>
        <NavLink to="/journal">Журнал</NavLink>
        <NavLink to="/admin">Метрики</NavLink>
        {useMocks && <span className="mode-label">Деморежим</span>}
      </nav>
      <main>
        <Routes>
          <Route path="/" element={<Navigate to={useMocks ? "/findings" : "/documents"} replace />} />
          <Route path="/documents" element={<DocumentsPage />} />
          <Route path="/findings" element={<FindingsPage />} />
          <Route path="/journal" element={<JournalPage />} />
          <Route path="/admin" element={<AdminPage />} />
        </Routes>
      </main>
    </>
  )
}
