/**
 * PortfolioPage — split panel:
 * Left panel: My Portfolio with Active Portfolio Tracker & Sales History
 * Right panel: AI Assistant (powered by Gemini)
 */

import { useState, useRef, useEffect } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  fetchPortfolioTracker,
  savePortfolioTracker,
  fetchSalesHistory,
  recordSale,
  deleteSale,
  askAssistant,
  TrackedPosition,
} from '../api/portfolio'
import './PortfolioPage.css'


/* ── AI Assistant Panel ─────────────────────────────────────── */

interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
}

function AssistantPanel() {
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      role: 'assistant',
      content:
        'Hello! I can analyze your portfolio holdings, evaluate risk factors, calculate stop-loss thresholds, or answer quantitative questions about any stock. What would you like to explore?',
    },
  ])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const messagesEndRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const handleSend = async () => {
    const query = input.trim()
    if (!query || sending) return
    setInput('')
    setMessages((prev) => [...prev, { role: 'user', content: query }])
    setSending(true)
    try {
      const res = await askAssistant(query)
      setMessages((prev) => [...prev, { role: 'assistant', content: res.explanation }])
    } catch (err: any) {
      const msg =
        err?.response?.data?.detail ||
        err?.message ||
        'Could not connect to AI assistant. Please check your network connection.'
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', content: `⚠️ Assistant Error: ${msg}` },
      ])
    } finally {
      setSending(false)
    }
  }


  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  return (
    <div className="assistant-panel card">
      <div className="assistant-panel__header">
        <div className="assistant-panel__icon">🤖</div>
        <div>
          <h3 style={{ fontFamily: 'var(--font-display)', fontWeight: 600, fontSize: 'var(--text-base)' }}>
            AI Assistant
          </h3>
          <p style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-3)' }}>
            Gemini Engine · Ask about portfolio risk, allocation, or stocks
          </p>
        </div>
      </div>

      <div className="assistant-panel__messages" id="assistant-messages">
        {messages.map((msg, i) => (
          <div
            key={i}
            className={`chat-bubble ${msg.role === 'user' ? 'chat-bubble-user' : 'chat-bubble-assistant'}`}
          >
            {msg.role === 'user' ? (
              msg.content
            ) : (
              <ReactMarkdown remarkPlugins={[remarkGfm]}>
                {msg.content}
              </ReactMarkdown>
            )}
          </div>
        ))}

        {sending && (
          <div className="chat-bubble chat-bubble-assistant" style={{ display: 'flex', gap: 'var(--space-2)', alignItems: 'center' }}>
            <div className="spinner" style={{ width: 14, height: 14 }} />
            <span className="text-dim">Analyzing quantitative model data…</span>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      <div className="assistant-panel__input-row">
        <textarea
          id="assistant-input"
          className="input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Ask about RELIANCE, your active portfolio risk, or stop loss..."
          rows={2}
          style={{ resize: 'none', flex: 1 }}
          aria-label="Assistant query input"
        />
        <button
          id="assistant-send-btn"
          className="btn btn-primary"
          onClick={handleSend}
          disabled={!input.trim() || sending}
          aria-label="Send message"
          style={{ flexShrink: 0, height: '100%', minHeight: 56 }}
        >
          {sending ? <div className="spinner" style={{ width: 16, height: 16 }} /> : (
            <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
              <path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z" />
            </svg>
          )}
        </button>
      </div>
    </div>
  )
}

/* ── Portfolio Tracker & Sales Panel ───────────────────────── */

function PortfolioTrackerPanel() {
  const queryClient = useQueryClient()
  const [preferLive, setPreferLive] = useState(false)

  // Tracker query
  const { data: trackerData, isLoading: trackerLoading, refetch: reloadTracker } = useQuery({
    queryKey: ['portfolio-tracker', preferLive],
    queryFn: () => fetchPortfolioTracker(preferLive),
  })

  // Sales history query
  const { data: salesData, isLoading: salesLoading } = useQuery({
    queryKey: ['portfolio-sales'],
    queryFn: fetchSalesHistory,
  })

  // State for editable positions
  const [rows, setRows] = useState<{ symbol: string; invested_amount: number; quantity: number }[]>([])
  const [editingSymbol, setEditingSymbol] = useState<string | null>(null)
  const [editInvested, setEditInvested] = useState<string>('')
  const [editQty, setEditQty] = useState<string>('')

  // Modal state for Add Additional Investment
  const [fundModalStock, setFundModalStock] = useState<{ symbol: string; invested_amount: number; quantity: number } | null>(null)
  const [fundAddInvested, setFundAddInvested] = useState<string>('')
  const [fundAddQty, setFundAddQty] = useState<string>('')

  // State for Top Add Holding Form
  const [newSymbol, setNewSymbol] = useState('')
  const [newInvested, setNewInvested] = useState('')
  const [newQty, setNewQty] = useState('')
  const [statusMsg, setStatusMsg] = useState('')

  // State for Record Sale Form
  const [showSaleForm, setShowSaleForm] = useState(false)
  const [saleSymbol, setSaleSymbol] = useState('')
  const [saleQty, setSaleQty] = useState('')
  const [saleAmount, setSaleAmount] = useState('')
  const [saleDate, setSaleDate] = useState(() => new Date().toISOString().split('T')[0])
  const [saleMsg, setSaleMsg] = useState('')

  // Sync rows from backend tracker data
  useEffect(() => {
    if (trackerData?.positions) {
      setRows(
        trackerData.positions.map((p) => ({
          symbol: p.Symbol,
          invested_amount: p['Invested Amount'],
          quantity: p.Quantity,
        }))
      )
      if (trackerData.positions.length > 0 && !saleSymbol) {
        setSaleSymbol(trackerData.positions[0].Symbol)
      }
    }
  }, [trackerData])

  // Save Mutation
  const saveMutation = useMutation({
    mutationFn: savePortfolioTracker,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['portfolio-tracker'] })
      setStatusMsg('Tracked holdings saved successfully ✓')
      setTimeout(() => setStatusMsg(''), 3000)
    },
    onError: (err: Error) => {
      setStatusMsg(`Save error: ${err.message}`)
    },
  })

  // Record Sale Mutation
  const saleMutation = useMutation({
    mutationFn: recordSale,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['portfolio-tracker'] })
      queryClient.invalidateQueries({ queryKey: ['portfolio-sales'] })
      setSaleMsg('Sale recorded successfully ✓')
      setShowSaleForm(false)
      setSaleQty('')
      setSaleAmount('')
      setTimeout(() => setSaleMsg(''), 3000)
    },
    onError: (err: Error) => {
      setSaleMsg(`Sale error: ${err.message}`)
    },
  })

  // Delete Sale Mutation
  const deleteSaleMutation = useMutation({
    mutationFn: deleteSale,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['portfolio-tracker'] })
      queryClient.invalidateQueries({ queryKey: ['portfolio-sales'] })
    },
  })

  // Normalizer helper
  const cleanSym = (s: string) => s.trim().toUpperCase().replace('.NS', '')
  const dbSym = (s: string) => {
    const raw = s.trim().toUpperCase()
    return raw.endsWith('.NS') || raw.endsWith('.BO') ? raw : `${raw}.NS`
  }

  // Check if top symbol already exists
  const matchingExisting = rows.find((r) => cleanSym(r.symbol) === cleanSym(newSymbol))

  // Handlers for active positions
  const handleAddPosition = (mode: 'new' | 'add_to_existing' | 'replace' = 'new') => {
    const sym = dbSym(newSymbol)
    const inv = parseFloat(newInvested)
    const qty = parseFloat(newQty)
    if (!newSymbol.trim() || isNaN(inv) || isNaN(qty) || inv < 0 || qty <= 0) return

    let updatedRows: { symbol: string; invested_amount: number; quantity: number }[] = []
    if (matchingExisting && mode === 'add_to_existing') {
      updatedRows = rows.map((r) => {
        if (cleanSym(r.symbol) === cleanSym(newSymbol)) {
          return {
            symbol: r.symbol,
            invested_amount: r.invested_amount + inv,
            quantity: r.quantity + qty,
          }
        }
        return r
      })
    } else if (matchingExisting && mode === 'replace') {
      updatedRows = rows.map((r) => {
        if (cleanSym(r.symbol) === cleanSym(newSymbol)) {
          return { symbol: r.symbol, invested_amount: inv, quantity: qty }
        }
        return r
      })
    } else {
      const filtered = rows.filter((r) => cleanSym(r.symbol) !== cleanSym(newSymbol))
      updatedRows = [...filtered, { symbol: sym, invested_amount: inv, quantity: qty }]
    }

    setRows(updatedRows)
    saveMutation.mutate(updatedRows)
    setNewSymbol('')
    setNewInvested('')
    setNewQty('')
  }

  const handleStartEditRow = (r: { symbol: string; invested_amount: number; quantity: number }) => {
    setEditingSymbol(r.symbol)
    setEditInvested(String(r.invested_amount))
    setEditQty(String(r.quantity))
  }

  const handleSaveEditRow = (sym: string) => {
    const inv = parseFloat(editInvested)
    const qty = parseFloat(editQty)
    if (isNaN(inv) || isNaN(qty) || inv < 0 || qty <= 0) return

    const updated = rows.map((r) =>
      r.symbol === sym ? { ...r, invested_amount: inv, quantity: qty } : r
    )
    setRows(updated)
    setEditingSymbol(null)
    saveMutation.mutate(updated)
  }

  const handleCancelEditRow = () => {
    setEditingSymbol(null)
  }

  const handleOpenFundModal = (r: { symbol: string; invested_amount: number; quantity: number }) => {
    setFundModalStock(r)
    setFundAddInvested('')
    setFundAddQty('')
  }

  const handleApplyAdditionalInvestment = (e: React.FormEvent) => {
    e.preventDefault()
    if (!fundModalStock) return
    const addInv = parseFloat(fundAddInvested) || 0
    const addQ = parseFloat(fundAddQty) || 0
    if (addInv <= 0 && addQ <= 0) return

    const updated = rows.map((r) => {
      if (r.symbol === fundModalStock.symbol) {
        return {
          symbol: r.symbol,
          invested_amount: r.invested_amount + addInv,
          quantity: r.quantity + addQ,
        }
      }
      return r
    })

    setRows(updated)
    setFundModalStock(null)
    saveMutation.mutate(updated)
  }

  const handleRemovePosition = (sym: string) => {
    if (!window.confirm(`Are you sure you want to remove ${cleanSym(sym)} from tracked positions?`)) return
    const updated = rows.filter((r) => r.symbol !== sym)
    setRows(updated)
    saveMutation.mutate(updated)
  }

  const handleSaveTracker = () => {
    saveMutation.mutate(rows)
  }

  const handleRecordSaleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const qty = parseFloat(saleQty)
    const amt = parseFloat(saleAmount)
    if (!saleSymbol || isNaN(qty) || isNaN(amt) || qty <= 0 || amt <= 0) return

    saleMutation.mutate({
      symbol: saleSymbol,
      quantity_sold: qty,
      total_sale_amount: amt,
      sell_date: saleDate,
    })
  }

  const summary = trackerData?.summary || {}
  const totalInvested = summary.total_invested || 0
  const totalCurrent = summary.total_current || 0
  const totalPnl = summary.total_pnl || 0
  const totalPnlPct = summary.total_pnl_pct

  return (
    <div className="portfolio-tracker-panel card">
      {/* ── Header ────────────────────────────────────────────── */}
      <div className="portfolio-tracker-panel__header">
        <div>
          <h3 style={{ fontFamily: 'var(--font-display)', fontWeight: 600, fontSize: 'var(--text-base)' }}>
            📁 My Portfolio Tracker
          </h3>
          <p style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-3)' }}>
            Track active holdings with live valuation, add investments, and audit sales history
          </p>
        </div>
        <div style={{ display: 'flex', gap: 'var(--space-2)' }}>
          <button
            className="btn btn-ghost btn-sm"
            onClick={() => reloadTracker()}
            disabled={trackerLoading}
            title="Reload latest market prices"
          >
            🔄 Refresh Prices
          </button>
        </div>
      </div>

      {/* ── Valuation Metric Summary Cards ────────────────────── */}
      <div className="tracker-metrics-grid">
        <div className="tracker-metric-card">
          <span className="tracker-metric-label">Total Invested</span>
          <span className="tracker-metric-value">₹{totalInvested.toLocaleString('en-IN', { maximumFractionDigits: 2 })}</span>
        </div>
        <div className="tracker-metric-card">
          <span className="tracker-metric-label">Current Value</span>
          <span className="tracker-metric-value">₹{totalCurrent.toLocaleString('en-IN', { maximumFractionDigits: 2 })}</span>
        </div>
        <div className="tracker-metric-card">
          <span className="tracker-metric-label">Profit / Loss</span>
          <span className={`tracker-metric-value ${totalPnl >= 0 ? 'text-bull' : 'text-danger'}`}>
            ₹{totalPnl.toLocaleString('en-IN', { maximumFractionDigits: 2 })}
            {totalPnlPct !== null && totalPnlPct !== undefined && (
              <span style={{ fontSize: 'var(--text-xs)', marginLeft: 'var(--space-1)' }}>
                ({(totalPnlPct * 100).toFixed(2)}%)
              </span>
            )}
          </span>
        </div>
      </div>

      {/* ── Active Holdings Section ─────────────────────────────── */}
      <div className="tracker-section">
        <div className="tracker-section__header">
          <h4 style={{ fontSize: 'var(--text-sm)', fontWeight: 600 }}>📌 Tracked Holdings ({rows.length})</h4>
          <label className="checkbox-wrapper" style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-2)' }}>
            <input
              type="checkbox"
              checked={preferLive}
              onChange={(e) => setPreferLive(e.target.checked)}
            />
            Live price overlay
          </label>
        </div>

        {/* Add Holding Row */}
        <div className="tracker-add-form">
          <input
            className="input"
            placeholder="Stock Symbol (e.g. VARROC, RELIANCE)"
            value={newSymbol}
            onChange={(e) => setNewSymbol(e.target.value)}
            style={{ flex: 2 }}
          />
          <input
            className="input"
            type="number"
            placeholder="Invested (₹)"
            value={newInvested}
            onChange={(e) => setNewInvested(e.target.value)}
            style={{ flex: 1.5 }}
          />
          <input
            className="input"
            type="number"
            placeholder="Qty / Shares"
            value={newQty}
            onChange={(e) => setNewQty(e.target.value)}
            style={{ flex: 1.2 }}
          />
          {!matchingExisting ? (
            <button className="btn btn-primary" onClick={() => handleAddPosition('new')} disabled={!newSymbol.trim() || !newInvested || !newQty}>
              + Add Holding
            </button>
          ) : (
            <div style={{ display: 'flex', gap: 'var(--space-1)' }}>
              <button className="btn btn-primary btn-sm" onClick={() => handleAddPosition('add_to_existing')} title="Add new funds & shares to existing holding">
                + Add to Existing
              </button>
              <button className="btn btn-ghost btn-sm" onClick={() => handleAddPosition('replace')} title="Replace existing holding values">
                Replace
              </button>
            </div>
          )}
        </div>

        {/* Existing position alert when typing */}
        {matchingExisting && newSymbol.trim() && (
          <div className="existing-holding-alert fade-in">
            <span>
              💡 <strong>{cleanSym(newSymbol)}</strong> is already in your portfolio: currently <strong>₹{matchingExisting.invested_amount.toLocaleString('en-IN')}</strong> invested ({matchingExisting.quantity} shares).
            </span>
          </div>
        )}

        {/* Table of positions */}
        <div className="table-responsive">
          <table className="data-table">
            <thead>
              <tr>
                <th>Stock</th>
                <th>Invested (₹)</th>
                <th>Qty</th>
                <th>Avg Cost</th>
                <th>Current Price</th>
                <th>Current Value</th>
                <th>P&amp;L</th>
                <th style={{ textAlign: 'right' }}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {trackerLoading ? (
                <tr>
                  <td colSpan={8} style={{ textAlign: 'center', padding: 'var(--space-4)' }}>
                    <div className="spinner" style={{ margin: '0 auto' }} />
                  </td>
                </tr>
              ) : rows.length === 0 ? (
                <tr>
                  <td colSpan={8} style={{ textAlign: 'center', color: 'var(--color-text-3)', padding: 'var(--space-4)' }}>
                    No active positions added yet. Use the form above to add your holdings.
                  </td>
                </tr>
              ) : (
                rows.map((r) => {
                  const detailed = trackerData?.positions.find(
                    (p) => cleanSym(p.Symbol) === cleanSym(r.symbol)
                  )
                  const isEditing = editingSymbol === r.symbol
                  const avgCost = r.quantity > 0 ? r.invested_amount / r.quantity : 0
                  const curPrice = detailed?.['Current Price']
                  const curAmt = curPrice !== null && curPrice !== undefined ? curPrice * r.quantity : detailed?.['Current Amount']
                  const pnl = curAmt !== null && curAmt !== undefined ? curAmt - r.invested_amount : detailed?.['P&L']
                  const pnlPct = pnl !== null && pnl !== undefined && r.invested_amount > 0 ? pnl / r.invested_amount : detailed?.['P&L %']

                  return (
                    <tr key={r.symbol} className={isEditing ? 'table-row-editing' : ''}>
                      <td style={{ fontWeight: 600 }}>
                        <span className="stock-tag">{cleanSym(r.symbol)}</span>
                      </td>

                      {/* Invested Amount Cell */}
                      <td>
                        {isEditing ? (
                          <input
                            type="number"
                            className="input input-sm inline-input"
                            value={editInvested}
                            onChange={(e) => setEditInvested(e.target.value)}
                            style={{ width: '110px' }}
                            placeholder="Invested ₹"
                          />
                        ) : (
                          `₹${r.invested_amount.toLocaleString('en-IN', { maximumFractionDigits: 2 })}`
                        )}
                      </td>

                      {/* Quantity Cell */}
                      <td>
                        {isEditing ? (
                          <input
                            type="number"
                            className="input input-sm inline-input"
                            value={editQty}
                            onChange={(e) => setEditQty(e.target.value)}
                            style={{ width: '80px' }}
                            placeholder="Qty"
                          />
                        ) : (
                          r.quantity
                        )}
                      </td>

                      <td>₹{avgCost.toFixed(2)}</td>

                      {/* Current Price */}
                      <td>
                        {curPrice !== null && curPrice !== undefined ? (
                          <span style={{ fontWeight: 600 }}>₹{curPrice.toFixed(2)}</span>
                        ) : (
                          <span style={{ color: 'var(--color-text-3)' }}>Fetching…</span>
                        )}
                      </td>

                      {/* Current Value */}
                      <td>
                        {curAmt !== null && curAmt !== undefined ? (
                          `₹${curAmt.toLocaleString('en-IN', { maximumFractionDigits: 2 })}`
                        ) : (
                          '—'
                        )}
                      </td>

                      {/* P&L */}
                      <td>
                        {pnl !== null && pnl !== undefined ? (
                          <span className={pnl >= 0 ? 'text-bull' : 'text-danger'} style={{ fontWeight: 600 }}>
                            {pnl >= 0 ? '+' : ''}₹{pnl.toLocaleString('en-IN', { maximumFractionDigits: 2 })}
                            {pnlPct !== null && pnlPct !== undefined && ` (${(pnlPct * 100).toFixed(1)}%)`}
                          </span>
                        ) : (
                          '—'
                        )}
                      </td>

                      {/* Actions */}
                      <td style={{ textAlign: 'right' }}>
                        <div style={{ display: 'inline-flex', gap: 'var(--space-1)', alignItems: 'center' }}>
                          {isEditing ? (
                            <>
                              <button
                                className="btn btn-primary btn-sm"
                                onClick={() => handleSaveEditRow(r.symbol)}
                                title="Save changes"
                              >
                                ✓ Save
                              </button>
                              <button
                                className="btn btn-ghost btn-sm"
                                onClick={handleCancelEditRow}
                                title="Cancel edit"
                              >
                                Cancel
                              </button>
                            </>
                          ) : (
                            <>
                              <button
                                className="btn-action-primary"
                                onClick={() => handleOpenFundModal(r)}
                                title="Add additional investment / buy more shares"
                              >
                                + Add Funds
                              </button>
                              <button
                                className="btn-action"
                                onClick={() => handleStartEditRow(r)}
                                title="Edit investment and quantity"
                              >
                                ✏️ Edit
                              </button>
                              <button
                                className="btn-remove"
                                onClick={() => handleRemovePosition(r.symbol)}
                                title={`Remove ${cleanSym(r.symbol)}`}
                              >
                                ×
                              </button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Global Save Indicator */}
        {rows.length > 0 && (
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 'var(--space-3)' }}>
            <button
              className="btn btn-primary"
              onClick={handleSaveTracker}
              disabled={saveMutation.isPending}
            >
              {saveMutation.isPending ? 'Saving…' : '💾 Save Tracker Positions'}
            </button>
            {statusMsg && (
              <span style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: statusMsg.includes('✓') ? 'var(--color-bull)' : 'var(--color-danger)' }}>
                {statusMsg}
              </span>
            )}
          </div>
        )}
      </div>

      {/* ── Add Additional Investment Modal ───────────────────── */}
      {fundModalStock && (
        <div className="invest-modal-overlay fade-in" onClick={() => setFundModalStock(null)}>
          <div className="invest-modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="invest-modal-header">
              <h4>💰 Add Additional Investment: {cleanSym(fundModalStock.symbol)}</h4>
              <button className="btn-close" onClick={() => setFundModalStock(null)}>×</button>
            </div>

            <div className="invest-modal-current">
              <div className="invest-stat-box">
                <span className="invest-stat-label">Current Invested</span>
                <span className="invest-stat-val">₹{fundModalStock.invested_amount.toLocaleString('en-IN')}</span>
              </div>
              <div className="invest-stat-box">
                <span className="invest-stat-label">Current Shares</span>
                <span className="invest-stat-val">{fundModalStock.quantity} shares</span>
              </div>
              <div className="invest-stat-box">
                <span className="invest-stat-label">Current Avg Cost</span>
                <span className="invest-stat-val">
                  ₹{(fundModalStock.quantity > 0 ? fundModalStock.invested_amount / fundModalStock.quantity : 0).toFixed(2)}
                </span>
              </div>
            </div>

            <form onSubmit={handleApplyAdditionalInvestment}>
              <div className="sale-form-grid" style={{ marginTop: 'var(--space-3)' }}>
                <div>
                  <label className="text-dim" style={{ fontSize: 'var(--text-xs)' }}>Additional Invested Amount (₹)</label>
                  <input
                    className="input"
                    type="number"
                    step="0.01"
                    placeholder="e.g. 101619"
                    value={fundAddInvested}
                    onChange={(e) => setFundAddInvested(e.target.value)}
                    required
                  />
                </div>
                <div>
                  <label className="text-dim" style={{ fontSize: 'var(--text-xs)' }}>Additional Shares (+Qty)</label>
                  <input
                    className="input"
                    type="number"
                    step="0.0001"
                    placeholder="e.g. 120"
                    value={fundAddQty}
                    onChange={(e) => setFundAddQty(e.target.value)}
                    required
                  />
                </div>
              </div>

              {/* Live Preview Calculation */}
              {(parseFloat(fundAddInvested) > 0 || parseFloat(fundAddQty) > 0) && (
                <div className="invest-preview-box fade-in">
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-2)' }}>
                    <strong>Projected New Position:</strong>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--text-xs)', marginTop: '4px' }}>
                    <span>Total Invested: <strong className="text-bull">₹{(fundModalStock.invested_amount + (parseFloat(fundAddInvested) || 0)).toLocaleString('en-IN')}</strong></span>
                    <span>Total Quantity: <strong>{fundModalStock.quantity + (parseFloat(fundAddQty) || 0)} shares</strong></span>
                    <span>New Avg Cost: <strong>₹{((fundModalStock.invested_amount + (parseFloat(fundAddInvested) || 0)) / (fundModalStock.quantity + (parseFloat(fundAddQty) || 0) || 1)).toFixed(2)}</strong></span>
                  </div>
                </div>
              )}

              <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 'var(--space-4)', gap: 'var(--space-2)' }}>
                <button type="button" className="btn btn-ghost" onClick={() => setFundModalStock(null)}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={saveMutation.isPending}>
                  {saveMutation.isPending ? 'Saving…' : '✓ Confirm & Save Investment'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      <hr className="divider" />

      {/* ── Record Sale & Sales History ───────────────────────── */}
      <div className="tracker-section">
        <div className="tracker-section__header">
          <div>
            <h4 style={{ fontSize: 'var(--text-sm)', fontWeight: 600 }}>💰 Realized Sales &amp; History</h4>
            <p style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-3)' }}>
              Total Realized P&amp;L:{' '}
              <strong className={(salesData?.total_realized_pnl || 0) >= 0 ? 'text-bull' : 'text-danger'}>
                ₹{(salesData?.total_realized_pnl || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })}
              </strong>
            </p>
          </div>
          <button
            className="btn btn-ghost btn-sm"
            onClick={() => setShowSaleForm(!showSaleForm)}
            disabled={rows.length === 0}
          >
            {showSaleForm ? 'Cancel' : '+ Record a Sale'}
          </button>
        </div>

        {/* Record Sale Expandable Form */}
        {showSaleForm && (
          <form onSubmit={handleRecordSaleSubmit} className="sale-form-card fade-in">
            <h5 style={{ fontSize: 'var(--text-xs)', textTransform: 'uppercase', color: 'var(--color-text-3)', marginBottom: 'var(--space-2)' }}>
              Log Stock Sale
            </h5>
            <div className="sale-form-grid">
              <div>
                <label className="text-dim" style={{ fontSize: 'var(--text-xs)' }}>Stock</label>
                <select
                  className="input"
                  value={saleSymbol}
                  onChange={(e) => setSaleSymbol(e.target.value)}
                  required
                >
                  {rows.map((r) => (
                    <option key={r.symbol} value={r.symbol}>
                      {r.symbol} ({r.quantity} available)
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="text-dim" style={{ fontSize: 'var(--text-xs)' }}>Qty to Sell</label>
                <input
                  className="input"
                  type="number"
                  step="0.0001"
                  placeholder="Quantity"
                  value={saleQty}
                  onChange={(e) => setSaleQty(e.target.value)}
                  required
                />
              </div>
              <div>
                <label className="text-dim" style={{ fontSize: 'var(--text-xs)' }}>Total Sale Value (₹)</label>
                <input
                  className="input"
                  type="number"
                  step="0.01"
                  placeholder="Total INR Amount"
                  value={saleAmount}
                  onChange={(e) => setSaleAmount(e.target.value)}
                  required
                />
              </div>
              <div>
                <label className="text-dim" style={{ fontSize: 'var(--text-xs)' }}>Sale Date</label>
                <input
                  className="input"
                  type="date"
                  value={saleDate}
                  onChange={(e) => setSaleDate(e.target.value)}
                  required
                />
              </div>
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 'var(--space-3)', gap: 'var(--space-2)' }}>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={saleMutation.isPending}
              >
                {saleMutation.isPending ? 'Recording…' : 'Submit Sale'}
              </button>
            </div>
            {saleMsg && (
              <p style={{ fontSize: 'var(--text-xs)', marginTop: 'var(--space-2)', color: saleMsg.includes('✓') ? 'var(--color-bull)' : 'var(--color-danger)' }}>
                {saleMsg}
              </p>
            )}
          </form>
        )}

        {/* Sales History Log Table */}
        <div className="table-responsive" style={{ maxHeight: '220px', overflowY: 'auto' }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Symbol</th>
                <th>Qty Sold</th>
                <th>Total Value</th>
                <th>Realized P&amp;L</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {salesLoading ? (
                <tr>
                  <td colSpan={6} style={{ textAlign: 'center', padding: 'var(--space-3)' }}>
                    <div className="spinner" style={{ margin: '0 auto' }} />
                  </td>
                </tr>
              ) : !salesData?.sales || salesData.sales.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ textAlign: 'center', color: 'var(--color-text-3)', padding: 'var(--space-3)' }}>
                    No recorded sales yet.
                  </td>
                </tr>
              ) : (
                salesData.sales.map((s, idx) => {
                  const sym = s.Symbol || s.symbol || ''
                  const qty = s.Quantity || s.quantity || 0
                  const amt = s['Total Amount'] || s.total_sale_amount || 0
                  const pnl = s['Realized P&L'] || s.realized_pnl || 0
                  const dt = s['Sell Date'] || s['Sale Date'] || s.sell_date || ''
                  const sId = s['Sale ID'] || s.id

                  return (
                    <tr key={idx}>
                      <td style={{ fontSize: 'var(--text-xs)' }}>{dt ? String(dt).split('T')[0] : '—'}</td>
                      <td style={{ fontWeight: 600 }}>{sym.replace('.NS', '')}</td>
                      <td>{qty}</td>
                      <td>₹{amt.toLocaleString('en-IN', { maximumFractionDigits: 2 })}</td>
                      <td>
                        <span className={pnl >= 0 ? 'text-bull' : 'text-danger'}>
                          ₹{pnl.toLocaleString('en-IN', { maximumFractionDigits: 2 })}
                        </span>
                      </td>
                      <td>
                        {sId && (
                          <button
                            className="btn-remove"
                            onClick={() => deleteSaleMutation.mutate(sId)}
                            title="Delete sale and restore shares"
                            disabled={deleteSaleMutation.isPending}
                          >
                            🗑
                          </button>
                        )}
                      </td>
                    </tr>
                  )
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

/* ── Page Layout ───────────────────────────────────────────── */

export default function PortfolioPage() {
  return (
    <div className="portfolio-page fade-in">
      <div className="portfolio-page__header">
        <h2 style={{ fontSize: 'var(--text-xl)', fontWeight: 700 }}>Portfolio &amp; AI Intelligence</h2>
        <p className="text-muted" style={{ fontSize: 'var(--text-sm)' }}>
          Manage your live portfolio positions, audit sales, and consult with the AI assistant
        </p>
      </div>
      <div className="portfolio-page__split">
        <PortfolioTrackerPanel />
        <AssistantPanel />
      </div>
    </div>
  )
}
