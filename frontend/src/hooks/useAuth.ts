/**
 * useAuth — Google OAuth via GIS (Google Identity Services) + JWT session.
 *
 * Flow:
 * 1. Check localStorage for a valid JWT session token.
 * 2. If found and not expired, restore user from token claims.
 * 3. If not found, show Google one-tap / button — on success POST id_token
 *    to /api/v1/auth/google → receive { jwt, user } → store in localStorage.
 */

import { useState, useEffect, useCallback } from 'react'
import { apiClient } from '../api/client'

export interface AuthUser {
  id: number
  email: string
  name: string | null
  picture_url: string | null
}

interface TokenClaims {
  user: AuthUser
  exp: number
}

const SESSION_KEY = 'jooju_session'
const DISCLAIMER_KEY = 'jooju_disclaimer_accepted'

function parseJwt(token: string): TokenClaims | null {
  try {
    const payload = token.split('.')[1]
    return JSON.parse(atob(payload))
  } catch {
    return null
  }
}

function loadSession(): { token: string; user: AuthUser } | null {
  try {
    const raw = localStorage.getItem(SESSION_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as { token: string; user?: AuthUser }
    const token = parsed.token
    if (!token) return null
    const claims = parseJwt(token)
    if (!claims) {
      if (parsed.user) return { token, user: parsed.user }
      return null
    }
    // Check expiry
    if (claims.exp && Date.now() / 1000 > claims.exp) {
      localStorage.removeItem(SESSION_KEY)
      return null
    }
    return { token, user: claims.user || parsed.user }
  } catch {
    return null
  }
}


function saveSession(token: string, user: AuthUser) {
  localStorage.setItem(SESSION_KEY, JSON.stringify({ token, user }))
}

function clearSession() {
  localStorage.removeItem(SESSION_KEY)
}

// ── Dev-mode local session ────────────────────────────────────────────────────
// Creates a fake-but-valid JWT payload (base64 only, no signature verification)
// purely to satisfy parseJwt() on next page load. Works without any backend.

const DEV_USER: AuthUser = {
  id: 0,
  email: 'dev@localhost',
  name: 'Developer',
  picture_url: null,
}

function makeDevToken(): string {
  const header  = btoa(JSON.stringify({ alg: 'none', typ: 'JWT' }))
  const payload = btoa(JSON.stringify({
    user: DEV_USER,
    exp: Math.floor(Date.now() / 1000) + 60 * 60 * 24 * 7, // 7 days
    iat: Math.floor(Date.now() / 1000),
  }))
  return `${header}.${payload}.dev`
}

// ─────────────────────────────────────────────────────────────────────────────

export function useAuth() {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const session = loadSession()
    if (session) {
      setUser(session.user)
      apiClient.defaults.headers.common['Authorization'] = `Bearer ${session.token}`
    }
    setLoading(false)
  }, [])

  const loginWithGoogle = useCallback(async (idToken: string) => {
    const res = await apiClient.post<{ jwt: string; user: AuthUser }>('/api/v1/auth/google', {
      id_token: idToken,
    })
    const { jwt, user: authUser } = res.data
    saveSession(jwt, authUser)
    apiClient.defaults.headers.common['Authorization'] = `Bearer ${jwt}`
    // Also mark disclaimer as accepted (was required pre-login)
    localStorage.setItem(DISCLAIMER_KEY, 'true')
    setUser(authUser)
  }, [])

  /**
   * Dev-only bypass — creates a local session entirely in the browser.
   * No network call, no backend required. Only rendered in the UI when
   * import.meta.env.DEV is true (tree-shaken out of production bundles).
   */
  const loginAsDev = useCallback(() => {
    const token = makeDevToken()
    saveSession(token, DEV_USER)
    apiClient.defaults.headers.common['Authorization'] = `Bearer ${token}`
    localStorage.setItem(DISCLAIMER_KEY, 'true')
    setUser(DEV_USER)   // ← triggers App.tsx re-render → navigates to /stock
  }, [])

  const logout = useCallback(() => {
    clearSession()
    delete apiClient.defaults.headers.common['Authorization']
    setUser(null)
    // Revoke Google session
    if (window.google?.accounts?.id) {
      window.google.accounts.id.disableAutoSelect()
    }
  }, [])

  return { user, loading, loginWithGoogle, loginAsDev, logout }
}

export { DISCLAIMER_KEY }
