/**
 * NavBar — fixed top navigation with logo, tab links, and user avatar.
 */

import { NavLink, useNavigate } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'
import './NavBar.css'

const TABS = [
  { path: '/trade',     label: 'Trade' },
  { path: '/portfolio', label: 'Portfolio' },
  { path: '/chadi',     label: 'Chadi' },
]

export default function NavBar() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  const handleLogout = () => {
    logout()
    navigate('/', { replace: true })
  }

  return (
    <header className="navbar">
      {/* Logo */}
      <div className="navbar__logo">
        <div className="navbar__logo-mark">J</div>
        <span className="navbar__logo-text">Jooju</span>
      </div>

      {/* Tabs */}
      <nav className="navbar__tabs" role="navigation" aria-label="Main navigation">
        {TABS.map((tab) => (
          <NavLink
            key={tab.path}
            to={tab.path}
            className={({ isActive }) =>
              `navbar__tab ${isActive ? 'navbar__tab--active' : ''}`
            }
            id={`nav-tab-${tab.label.toLowerCase()}`}
          >
            {tab.label}
          </NavLink>
        ))}
      </nav>

      {/* User avatar + logout */}
      {user && (
        <div className="navbar__user">
          <button
            className="navbar__avatar"
            onClick={handleLogout}
            title={`${user.name ?? user.email} — Click to sign out`}
            id="navbar-avatar-btn"
            aria-label="Sign out"
          >
            {user.picture_url ? (
              <img src={user.picture_url} alt={user.name ?? 'User'} referrerPolicy="no-referrer" />
            ) : (
              <span>{(user.name ?? user.email).charAt(0).toUpperCase()}</span>
            )}
          </button>
        </div>
      )}
    </header>
  )
}
