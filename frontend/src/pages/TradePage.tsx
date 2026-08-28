/**
 * TradePage — comprehensive market trading signals and rankings.
 * Two distinct panels:
 * 1. Stocks Panel:
 *    - Top Indian Stocks & Top Indian Emerging Stocks (side-by-side)
 *    - Top US Stocks & Top US Emerging Stocks (side-by-side)
 * 2. Options Panel:
 *    - Today's Signal (Analytical) & Today's Signal (ML) (side-by-side)
 *    - Tomorrow's Signal (below)
 */

import { useQuery } from '@tanstack/react-query'
import { fetchTopStocks } from '../api/stocks'
import { fetchTodayPrediction, fetchTomorrowPrediction } from '../api/predictions'
import StockTable from '../components/StockTable'
import SignalCard from '../components/SignalCard'
import './TradePage.css'

export default function TradePage() {
  // ─── Stocks Queries ──────────────────────────────────────────
  const indiaTopQ = useQuery({
    queryKey: ['stocks', 'india_top'],
    queryFn: () => fetchTopStocks({ market: 'india_top', limit: 10 }),
    refetchInterval: 15 * 60 * 1000,
  })

  const indiaEmergingQ = useQuery({
    queryKey: ['stocks', 'india_emerging'],
    queryFn: () => fetchTopStocks({ market: 'india_emerging', limit: 10 }),
    refetchInterval: 15 * 60 * 1000,
  })

  const usTopQ = useQuery({
    queryKey: ['stocks', 'us_top'],
    queryFn: () => fetchTopStocks({ market: 'us_top', limit: 10 }),
    refetchInterval: 15 * 60 * 1000,
  })

  const usEmergingQ = useQuery({
    queryKey: ['stocks', 'us_emerging'],
    queryFn: () => fetchTopStocks({ market: 'us_emerging', limit: 10 }),
    refetchInterval: 15 * 60 * 1000,
  })

  // ─── Options Queries ─────────────────────────────────────────
  const todayAnalyticalQ = useQuery({
    queryKey: ['predictions', 'today', 'analytical'],
    queryFn: () => fetchTodayPrediction('analytical'),
    refetchInterval: 5 * 60 * 1000,
  })

  const todayMlQ = useQuery({
    queryKey: ['predictions', 'today', 'ml'],
    queryFn: () => fetchTodayPrediction('ml'),
    refetchInterval: 5 * 60 * 1000,
  })

  const tomorrowQ = useQuery({
    queryKey: ['predictions', 'tomorrow'],
    queryFn: fetchTomorrowPrediction,
    refetchInterval: 5 * 60 * 1000,
  })

  return (
    <div className="trade-page fade-in">
      <div className="trade-page__header">
        <h2 className="trade-page__title">Trade Intelligence</h2>
        <p className="trade-page__desc text-muted">
          Multi-factor stock rankings and daily options direction signals
        </p>
      </div>

      {/* ── PANEL 1: STOCKS ───────────────────────────────────────── */}
      <section className="trade-panel" aria-label="Stock Intelligence">
        <div className="trade-panel__header">
          <div className="trade-panel__title-wrap">
            <span className="trade-panel__icon">📊</span>
            <div>
              <h3 className="trade-panel__title">Stock Rankings</h3>
              <p className="trade-panel__subtitle text-muted">
                Composite multi-factor scores updated daily
              </p>
            </div>
          </div>
        </div>

        {/* Row 1: Indian Stocks */}
        <div className="trade-panel__grid-2">
          <StockTable
            title="Top Indian Stocks"
            flag="🇮🇳"
            stocks={indiaTopQ.data?.stocks ?? []}
            loading={indiaTopQ.isLoading}
          />
          <StockTable
            title="Top Indian Emerging Stocks"
            flag="🚀 🇮🇳"
            stocks={indiaEmergingQ.data?.stocks ?? []}
            loading={indiaEmergingQ.isLoading}
          />
        </div>

        {/* Row 2: US Stocks */}
        <div className="trade-panel__grid-2">
          <StockTable
            title="Top US Stocks"
            flag="🇺🇸"
            stocks={usTopQ.data?.stocks ?? []}
            loading={usTopQ.isLoading}
          />
          <StockTable
            title="Top US Emerging Stocks"
            flag="🚀 🇺🇸"
            stocks={usEmergingQ.data?.stocks ?? []}
            loading={usEmergingQ.isLoading}
          />
        </div>
      </section>

      {/* ── PANEL 2: OPTIONS ──────────────────────────────────────── */}
      <section className="trade-panel" aria-label="Options Intelligence">
        <div className="trade-panel__header">
          <div className="trade-panel__title-wrap">
            <span className="trade-panel__icon">⚡</span>
            <div>
              <h3 className="trade-panel__title">Options Signals</h3>
              <p className="trade-panel__subtitle text-muted">
                Intraday direction forecasts for Nifty 50, Bank Nifty, Finnifty, Midcap, and SENSEX
              </p>
            </div>
          </div>
        </div>

        {/* Top Row: Today's Signals (Analytical & ML Side-by-Side) */}
        <div className="trade-panel__grid-2">
          <SignalCard
            title="Today's Signal (Analytical)"
            subtitle="100-day historical tail factor model (updated 9:16 AM)"
            prediction={todayAnalyticalQ.data}
            loading={todayAnalyticalQ.isLoading}
          />
          <SignalCard
            title="Today's Signal (ML)"
            subtitle="Probabilistic binary classifier + Bayesian fusion (updated 9:16 AM)"
            prediction={todayMlQ.data}
            loading={todayMlQ.isLoading}
          />
        </div>

        {/* Bottom Row: Tomorrow's Signal */}
        <div className="trade-panel__single-row">
          <SignalCard
            title="Tomorrow's Signal"
            subtitle="Next-day pre-market forecast (updated after 3:31 PM IST)"
            prediction={tomorrowQ.data}
            loading={tomorrowQ.isLoading}
          />
        </div>

        {/* Accuracy Reference Matrix */}
        <div className="trade-panel__reference" style={{ marginTop: '2rem', padding: '1rem', background: 'var(--surface-sunken)', borderRadius: '8px' }}>
          <h4 style={{ marginBottom: '1rem', borderBottom: '1px solid var(--border-subtle)', paddingBottom: '0.5rem' }}>
            🧠 Optimal Model Configuration Reference (August 2026 Walk-Forward Evaluation)
          </h4>
          <p className="text-muted" style={{ marginBottom: '1rem', fontSize: '0.9rem' }}>
            This permanent matrix defines the optimal strategy to trust per index and option direction, remaining static unless mathematically proven otherwise by new regime experiments.
          </p>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.9rem' }}>
              <thead>
                <tr style={{ borderBottom: '2px solid var(--border-subtle)', textAlign: 'left' }}>
                  <th style={{ padding: '0.5rem' }}>Index</th>
                  <th style={{ padding: '0.5rem' }}>Direction</th>
                  <th style={{ padding: '0.5rem' }}>🏆 Optimal Model Choice</th>
                  <th style={{ padding: '0.5rem' }}>Win Rate</th>
                  <th style={{ padding: '0.5rem' }}>Cum. Return</th>
                  <th style={{ padding: '0.5rem' }}>Rationale</th>
                </tr>
              </thead>
              <tbody>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '0.5rem' }}><b>NSE Midcap</b></td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-success)' }}><b>CALL</b></td>
                  <td style={{ padding: '0.5rem' }}><b>Next-Day Gap ML</b></td>
                  <td style={{ padding: '0.5rem' }}>69.1%</td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-success)' }}>+30.2%</td>
                  <td style={{ padding: '0.5rem' }}>Highly predictable Bayesian GBT gap edge.</td>
                </tr>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '0.5rem' }}>NSE Midcap</td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-danger)' }}><b>PUT</b></td>
                  <td style={{ padding: '0.5rem' }}>Same-Day Math Baseline</td>
                  <td style={{ padding: '0.5rem' }}>46.3%</td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-success)' }}>+4.8%</td>
                  <td style={{ padding: '0.5rem' }}>ML avoids shorting gaps. Intraday math captures baseline returns.</td>
                </tr>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '0.5rem' }}><b>SENSEX</b></td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-success)' }}><b>CALL</b></td>
                  <td style={{ padding: '0.5rem' }}><b>Next-Day Gap ML</b></td>
                  <td style={{ padding: '0.5rem' }}>55.5%</td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-success)' }}>+5.5%</td>
                  <td style={{ padding: '0.5rem' }}>Consistent gap-up edge.</td>
                </tr>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '0.5rem' }}><b>SENSEX</b></td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-danger)' }}><b>PUT</b></td>
                  <td style={{ padding: '0.5rem' }}><b>Same-Day ML Engine</b></td>
                  <td style={{ padding: '0.5rem' }}>62.9%</td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-success)' }}>+5.7%</td>
                  <td style={{ padding: '0.5rem' }}>Standout scenario. Highly accurate at identifying intraday breakdowns.</td>
                </tr>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '0.5rem' }}><b>Bank Nifty</b></td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-success)' }}><b>CALL</b></td>
                  <td style={{ padding: '0.5rem' }}><b>Next-Day Gap ML</b></td>
                  <td style={{ padding: '0.5rem' }}>55.1%</td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-success)' }}>+6.0%</td>
                  <td style={{ padding: '0.5rem' }}>Captures overnight momentum effectively.</td>
                </tr>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '0.5rem' }}>Bank Nifty</td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-danger)' }}><b>PUT</b></td>
                  <td style={{ padding: '0.5rem' }}>Same-Day Math Baseline</td>
                  <td style={{ padding: '0.5rem' }}>58.8%</td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-success)' }}>+2.9%</td>
                  <td style={{ padding: '0.5rem' }}>Higher win-rate and less churn vs intraday ML.</td>
                </tr>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '0.5rem' }}><b>Nifty 50</b></td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-success)' }}><b>CALL</b></td>
                  <td style={{ padding: '0.5rem' }}><b>Next-Day Gap ML</b></td>
                  <td style={{ padding: '0.5rem' }}>55.7%</td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-success)' }}>+12.2%</td>
                  <td style={{ padding: '0.5rem' }}>Strong +12% return catching gap momentum.</td>
                </tr>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '0.5rem' }}>Nifty 50</td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-danger)' }}><b>PUT</b></td>
                  <td style={{ padding: '0.5rem' }}>Same-Day Math Baseline</td>
                  <td style={{ padding: '0.5rem' }}>60.0%</td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-success)' }}>+2.5%</td>
                  <td style={{ padding: '0.5rem' }}>ML models underperformed on Nifty shorts, defaulting to Math.</td>
                </tr>
                <tr style={{ borderBottom: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: '0.5rem' }}><b>Finnifty</b></td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-success)' }}><b>CALL</b></td>
                  <td style={{ padding: '0.5rem' }}>Same-Day Math Baseline</td>
                  <td style={{ padding: '0.5rem' }}>66.7%</td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-success)' }}>+2.6%</td>
                  <td style={{ padding: '0.5rem' }}>Finnifty gaps are noisy (-3% return). Trade strictly intraday.</td>
                </tr>
                <tr style={{ borderBottom: 'none' }}>
                  <td style={{ padding: '0.5rem' }}><b>Finnifty</b></td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-danger)' }}><b>PUT</b></td>
                  <td style={{ padding: '0.5rem' }}><b>Same-Day Math Baseline</b></td>
                  <td style={{ padding: '0.5rem' }}>77.8%</td>
                  <td style={{ padding: '0.5rem', color: 'var(--color-success)' }}>+6.9%</td>
                  <td style={{ padding: '0.5rem' }}>Highest win-rate across the entire intraday suite.</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </div>
  )
}
