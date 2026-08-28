/**
 * ChadiPage — phone number registration for WhatsApp notification relay.
 */

import { useState, useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import { registerPhone, getChadiStatus } from '../api/chadi'
import './ChadiPage.css'

export default function ChadiPage() {
  const [phone, setPhone] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [result, setResult] = useState<{ status: string; message: string } | null>(null)

  const { data: currentStatus } = useQuery({
    queryKey: ['chadi-status'],
    queryFn: getChadiStatus,
    staleTime: 60_000,
  })

  useEffect(() => {
    if (currentStatus?.phone_number) {
      setPhone(currentStatus.phone_number)
    }
  }, [currentStatus])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const trimmed = phone.trim()
    if (!trimmed) return

    setSubmitting(true)
    setResult(null)
    try {
      const res = await registerPhone(trimmed)
      setResult({ status: res.status, message: res.message })
    } catch {
      setResult({ status: 'error', message: 'Failed to connect. Please try again.' })
    } finally {
      setSubmitting(false)
    }
  }

  const isConnected = currentStatus?.status === 'connected'

  return (
    <div className="chadi-page fade-in">
      {/* Icon + heading */}
      <div className="chadi-page__hero">
        <div className="chadi-page__icon-wrap">
          <span className="chadi-page__icon">📱</span>
        </div>
        <h2 className="chadi-page__title">chADi — WhatsApp Notifications</h2>
        <p className="chadi-page__desc">
          Connect your WhatsApp to receive trading signals, options alerts, and portfolio
          updates the moment they're generated — directly in your chat.
        </p>
      </div>

      {/* Connection card */}
      <div className="chadi-page__card card">
        {/* Current status indicator */}
        <div className="chadi-page__status">
          <div className={`status-dot ${isConnected ? 'status-dot--connected' : 'status-dot--disconnected'}`} />
          <span style={{ fontSize: 'var(--text-sm)', color: 'var(--color-text-2)' }}>
            {isConnected
              ? `Connected — ${currentStatus?.phone_number}`
              : 'Not connected'}
          </span>
        </div>

        <hr className="divider" />

        {/* Form */}
        <form onSubmit={handleSubmit} className="chadi-page__form" id="chadi-phone-form">
          <label htmlFor="chadi-phone-input" style={{ fontSize: 'var(--text-sm)', color: 'var(--color-text-2)', fontWeight: 500 }}>
            Phone number (with country code)
          </label>
          <div className="chadi-page__input-row">
            <input
              id="chadi-phone-input"
              type="tel"
              className="input"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="+91 9XXXXXXXXX or +1 (555) 000-0000"
              required
              pattern="^\+[1-9]\d{6,14}$"
              title="Enter phone with country code, e.g. +919876543210"
              aria-label="WhatsApp phone number"
              style={{ flex: 1 }}
            />
            <button
              id="chadi-connect-btn"
              type="submit"
              className="btn btn-primary"
              disabled={submitting || !phone.trim()}
              style={{ flexShrink: 0 }}
            >
              {submitting ? <div className="spinner" style={{ width: 16, height: 16 }} /> : 'Connect WhatsApp'}
            </button>
          </div>

          {/* Validation hint */}
          <p style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-3)' }}>
            Include your country code, e.g. +91 for India, +1 for US
          </p>
        </form>

        {/* Result message */}
        {result && (
          <div
            className={`chadi-page__result ${result.status === 'error' ? 'chadi-page__result--error' : 'chadi-page__result--success'}`}
            role="alert"
          >
            {result.status === 'connected' ? '✅' : result.status === 'pending' ? '⏳' : '❌'}&nbsp;
            {result.message}
          </div>
        )}
      </div>

      {/* What you'll receive section */}
      <div className="chadi-page__features card">
        <h3 style={{ fontFamily: 'var(--font-display)', fontWeight: 600, fontSize: 'var(--text-base)', marginBottom: 'var(--space-4)' }}>
          What you'll receive
        </h3>
        <div className="chadi-page__feature-list">
          {[
            { icon: '📈', label: 'Options signals', desc: 'Today\'s CALL/PUT direction after 9:16 AM' },
            { icon: '🔮', label: 'Tomorrow\'s prediction', desc: 'Next day forecast after 3:31 PM' },
            { icon: '⚡', label: 'Trade alerts', desc: 'Algorithmic trade execution notifications' },
            { icon: '🛑', label: 'Stop-loss warnings', desc: 'When your holdings hit risk thresholds' },
          ].map((f) => (
            <div key={f.label} className="feature-item">
              <span className="feature-item__icon">{f.icon}</span>
              <div>
                <div style={{ fontWeight: 500, fontSize: 'var(--text-sm)' }}>{f.label}</div>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-3)' }}>{f.desc}</div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
