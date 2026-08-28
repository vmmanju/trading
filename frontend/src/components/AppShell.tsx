/**
 * AppShell — wraps authenticated content with NavBar and tab layout.
 */

import { ReactNode } from 'react'
import NavBar from './NavBar'

interface Props {
  children: ReactNode
}

export default function AppShell({ children }: Props) {
  return (
    <div style={{
      minHeight: '100vh',
      display: 'flex',
      flexDirection: 'column',
      background: 'var(--color-bg)',
    }}>
      <NavBar />
      <main style={{
        flex: 1,
        padding: 'var(--space-8)',
        maxWidth: '1280px',
        width: '100%',
        margin: '0 auto',
        animationName: 'fadeIn',
        animationDuration: '0.3s',
        animationFillMode: 'both',
      }}>
        {children}
      </main>
    </div>
  )
}
