import { NavLink, Navigate, Route, Routes } from 'react-router-dom'
import { useMocks } from './api/client'
import { AdminPage } from './pages/AdminPage'
import { DocumentsPage } from './pages/DocumentsPage'
import { FindingsPage } from './pages/FindingsPage'

export function App() {
  return (
    <>
      <nav className="nav">
        <NavLink to="/documents">Документы</NavLink>
        <NavLink to="/findings">Находки</NavLink>
        <NavLink to="/admin">Админка</NavLink>
        {useMocks && <span>моковые данные</span>}
      </nav>
      <main>
        <Routes>
          <Route path="/" element={<Navigate to="/findings" replace />} />
          <Route path="/documents" element={<DocumentsPage />} />
          <Route path="/findings" element={<FindingsPage />} />
          <Route path="/admin" element={<AdminPage />} />
        </Routes>
      </main>
    </>
  )
}
