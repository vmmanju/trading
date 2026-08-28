/**
 * LandingPage — the pre-auth entry point.
 *
 * Dev mode  (npm run dev): instant one-click login, no Google ID required.
 * Production (npm run build): Google OAuth with disclaimer gate.
 */

import { useState, useEffect, useCallback, useRef } from 'react'
import { useAuth, DISCLAIMER_KEY } from '../hooks/useAuth'

// True only during `npm run dev` — Vite replaces this at build time
const IS_DEV = import.meta.env.DEV
const GOOGLE_CLIENT_ID =
  import.meta.env.VITE_GOOGLE_CLIENT_ID ||
  '50634892143-aeimjf4m9s01sk2d275ril5vre47cjh7.apps.googleusercontent.com'

export default function LandingPage() {
  const { loginWithGoogle, loginAsDev } = useAuth()
  const [disclaimerAccepted, setDisclaimerAccepted] = useState(() => {
    return localStorage.getItem(DISCLAIMER_KEY) === 'true'
  })
  const [error, setError] = useState<string | null>(null)
  const [signingIn, setSigningIn] = useState(false)
  const googleBtnRef = useRef<HTMLDivElement>(null)

  const handleCredential = useCallback(
    async (response: { credential: string }) => {
      setSigningIn(true)
      setError(null)
      try {
        await loginWithGoogle(response.credential)
      } catch (err: unknown) {
        console.error('Login error:', err)
        const msg = err instanceof Error ? err.message : 'Sign-in failed. Please try again.'
        setError(msg)
      } finally {
        setSigningIn(false)
      }
    },
    [loginWithGoogle],
  )

  // Initialize Google Identity Services
  useEffect(() => {
    if (!GOOGLE_CLIENT_ID) return

    const initGIS = () => {
      if (!window.google?.accounts?.id) return
      try {
        window.google.accounts.id.initialize({
          client_id: GOOGLE_CLIENT_ID,
          callback: handleCredential,
          auto_select: false,
        })

        if (googleBtnRef.current) {
          googleBtnRef.current.innerHTML = ''
          window.google.accounts.id.renderButton(googleBtnRef.current, {
            theme: 'outline',
            size: 'large',
            text: 'continue_with',
            shape: 'rectangular',
            width: 300,
          })
        }
      } catch (err) {
        console.error('GIS init error:', err)
      }
    }

    if (window.google?.accounts?.id) {
      initGIS()
    } else {
      const timer = setInterval(() => {
        if (window.google?.accounts?.id) {
          clearInterval(timer)
          initGIS()
        }
      }, 200)
      return () => clearInterval(timer)
    }
  }, [handleCredential])

  // Fallback manual button handler (when GIS button not rendered)
  const handleManualSignIn = useCallback(() => {
    if (!disclaimerAccepted || !GOOGLE_CLIENT_ID) return
    window.google?.accounts?.id.prompt()
  }, [disclaimerAccepted])


  return (
    <div style={{
      minHeight: '100vh',
      display: 'flex',
      flexDirection: 'column',
      background: 'var(--color-bg)',
      position: 'relative',
      overflow: 'hidden',
    }}>
      {/* Subtle radial glow */}
      <div style={{
        position: 'absolute',
        top: '30%',
        left: '50%',
        transform: 'translate(-50%, -50%)',
        width: '600px',
        height: '600px',
        background: 'radial-gradient(circle, rgba(0,201,167,0.06) 0%, transparent 70%)',
        pointerEvents: 'none',
      }} />

      {/* Logo */}
      <header style={{
        padding: 'var(--space-6) var(--space-8)',
        display: 'flex',
        alignItems: 'center',
        gap: 'var(--space-3)',
        position: 'relative',
        zIndex: 1,
      }}>
        <div style={{
          width: 36,
          height: 36,
          background: 'var(--color-accent)',
          borderRadius: 'var(--radius-sm)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          fontSize: '1rem',
          fontWeight: 700,
          color: '#0d0d12',
          fontFamily: 'var(--font-display)',
        }}>J</div>
        <span style={{
          fontFamily: 'var(--font-display)',
          fontWeight: 600,
          fontSize: 'var(--text-md)',
          letterSpacing: '-0.02em',
        }}>Jooju</span>
      </header>

      {/* Main content */}
      <main style={{
        flex: 1,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 'var(--space-8)',
        position: 'relative',
        zIndex: 1,
        gap: 'var(--space-8)',
      }}>
        {/* Headline */}
        <div style={{ textAlign: 'center', maxWidth: '600px' }}>
          <h1 style={{
            fontSize: 'clamp(2rem, 5vw, var(--text-4xl))',
            fontFamily: 'var(--font-display)',
            fontWeight: 700,
            letterSpacing: '-0.04em',
            lineHeight: 1.1,
            marginBottom: 'var(--space-5)',
            color: 'var(--color-text)',
          }}>
            Stock analysis, portfolio<br />intelligence &amp; options signal
          </h1>
          <p style={{
            fontSize: 'var(--text-md)',
            color: 'var(--color-text-2)',
            lineHeight: 1.7,
          }}>
            Data-driven signals to help you make informed decisions.<br />
            Not advice — just intelligent analysis.
          </p>
        </div>

        {/* Login card */}
        <div className="card" style={{
          width: '100%',
          maxWidth: '440px',
          display: 'flex',
          flexDirection: 'column',
          gap: 'var(--space-6)',
        }}>
          {/* Disclaimer */}
          <div style={{
            background: 'rgba(245, 158, 11, 0.06)',
            border: '1px solid rgba(245, 158, 11, 0.2)',
            borderRadius: 'var(--radius-md)',
            padding: 'var(--space-4)',
          }}>
            <p style={{
              fontSize: 'var(--text-sm)',
              color: 'var(--color-text-2)',
              lineHeight: 1.65,
              fontStyle: 'italic',
            }}>
              ⚠️ All analysis provided here is purely informational and does not constitute
              investment advice or a recommendation to trade. Markets carry inherent risk —
              always exercise your own judgment and trade responsibly.
            </p>
          </div>

          {/* Checkbox */}
          <label className="checkbox-wrapper" style={{ userSelect: 'none' }}>
            <input
              type="checkbox"
              checked={disclaimerAccepted}
              onChange={(e) => setDisclaimerAccepted(e.target.checked)}
              id="disclaimer-checkbox"
            />
            <span style={{ fontSize: 'var(--text-sm)', color: 'var(--color-text-2)', lineHeight: 1.5 }}>
              I have read and accept the above disclaimer
            </span>
          </label>

          {/* ── DEV MODE BYPASS ──────────────────────────────── */}
          {IS_DEV && (
            <div style={{
              display: 'flex',
              flexDirection: 'column',
              gap: 'var(--space-3)',
            }}>
              <div style={{
                background: 'rgba(0,201,167,0.07)',
                border: '1px dashed rgba(0,201,167,0.35)',
                borderRadius: 'var(--radius-md)',
                padding: 'var(--space-3) var(--space-4)',
                fontSize: 'var(--text-xs)',
                color: 'var(--color-accent)',
                textAlign: 'center',
              }}>
                🛠 Dev mode — Google OAuth is skipped locally
              </div>
              <button
                id="dev-login-btn"
                className="btn btn-primary"
                disabled={!disclaimerAccepted || signingIn}
                onClick={() => {
                  if (!disclaimerAccepted || signingIn) return
                  setError(null)
                  try {
                    loginAsDev()
                  } catch (e: unknown) {
                    setError(e instanceof Error ? e.message : 'Dev login failed')
                  }
                }}
                style={{ width: '100%' }}
              >
                {signingIn
                  ? <div className="spinner" style={{ width: 16, height: 16 }} />
                  : '⚡ Continue as Developer'}
              </button>
            </div>
          )}

          {/* ── GOOGLE SIGN-IN (production only) ─────────────── */}
          {!IS_DEV && (
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 'var(--space-3)' }}>
            {/* GIS rendered button */}
            <div
              ref={googleBtnRef}
              id="google-signin-btn"
              style={{
                opacity: disclaimerAccepted ? 1 : 0.35,
                pointerEvents: disclaimerAccepted ? 'auto' : 'none',
                transition: 'opacity var(--transition-normal)',
                minHeight: 44,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            />

            {/* Fallback button when GIS doesn't auto-render or no client ID */}
            {(!GOOGLE_CLIENT_ID || !window.google?.accounts?.id) && (
              <button
                className="btn btn-google"
                disabled={!disclaimerAccepted || signingIn}
                onClick={handleManualSignIn}
                id="google-signin-fallback-btn"
                style={{ width: '100%', maxWidth: 300 }}
              >
                {signingIn ? (
                  <div className="spinner" style={{ width: 18, height: 18 }} />
                ) : (
                  <svg width="18" height="18" viewBox="0 0 18 18" fill="none">
                    <path d="M17.64 9.2045c0-.638-.0573-1.252-.1636-1.8409H9v3.4813h4.8436c-.2086 1.125-.8427 2.0782-1.7959 2.7164v2.2581h2.9087c1.7018-1.5668 2.6836-3.874 2.6836-6.6149z" fill="#4285F4"/>
                    <path d="M9 18c2.43 0 4.4673-.8059 5.9564-2.1818l-2.9087-2.2581c-.8059.54-1.8368.859-3.0477.859-2.344 0-4.3282-1.5836-5.036-3.7104H.9574v2.3318C2.4382 15.9832 5.4818 18 9 18z" fill="#34A853"/>
                    <path d="M3.964 10.71c-.18-.54-.2822-1.1168-.2822-1.71s.1023-1.17.2822-1.71V4.9582H.9574C.3477 6.1732 0 7.5477 0 9s.3477 2.8268.9573 4.0418L3.964 10.71z" fill="#FBBC05"/>
                    <path d="M9 3.5795c1.3214 0 2.5077.4541 3.4405 1.346l2.5813-2.5814C13.4632.8918 11.4259 0 9 0 5.4818 0 2.4382 2.0168.9574 4.9582L3.964 7.29C4.6718 5.1632 6.656 3.5795 9 3.5795z" fill="#EA4335"/>
                  </svg>
                )}
                {signingIn ? 'Signing in…' : 'Continue with Google'}
              </button>
            )}

            {error && (
              <p style={{ fontSize: 'var(--text-sm)', color: 'var(--color-danger)', textAlign: 'center' }}>
                {error}
              </p>
            )}

            {!disclaimerAccepted && (
              <p style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-3)', textAlign: 'center' }}>
                Please accept the disclaimer to continue
              </p>
            )}
          </div>
          )}
        </div>
      </main>

      {/* Footer */}
      <footer style={{
        padding: 'var(--space-5) var(--space-8)',
        textAlign: 'center',
        color: 'var(--color-text-3)',
        fontSize: 'var(--text-xs)',
        position: 'relative',
        zIndex: 1,
      }}>
        © {new Date().getFullYear()} Jooju · For personal use only
      </footer>
    </div>
  )
}
