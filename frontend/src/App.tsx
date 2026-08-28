import { Routes, Route, Navigate } from 'react-router-dom'
import { useAuth } from './hooks/useAuth'
import LandingPage from './pages/LandingPage'
import AppShell from './components/AppShell'
import TradePage from './pages/TradePage'
import PortfolioPage from './pages/PortfolioPage'
import ChadiPage from './pages/ChadiPage'

export default function App() {
  const { user, loading } = useAuth()

  if (loading) {
    return (
      <div style={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        background: 'var(--color-bg)',
      }}>
        <div className="spinner" />
      </div>
    )
  }

  if (!user) {
    return <LandingPage />
  }

  return (
    <AppShell>
      <Routes>
        <Route path="/" element={<Navigate to="/trade" replace />} />
        <Route path="/trade" element={<TradePage />} />
        <Route path="/stock" element={<Navigate to="/trade" replace />} />
        <Route path="/portfolio" element={<PortfolioPage />} />
        <Route path="/chadi" element={<ChadiPage />} />
        <Route path="*" element={<Navigate to="/trade" replace />} />
      </Routes>
    </AppShell>
  )
}
