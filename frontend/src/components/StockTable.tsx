/**
 * StockTable — ranked stocks table with score bar and signal badge.
 */

import { StockEntry } from '../api/stocks'
import './StockTable.css'

interface Props {
  stocks: StockEntry[]
  loading?: boolean
  title: string
  flag?: string
}

function ScoreBar({ score }: { score: number }) {
  return (
    <div className="score-bar">
      <div
        className="score-bar__fill"
        style={{
          width: `${score}%`,
          background: score >= 70
            ? 'var(--color-bull)'
            : score >= 40
            ? 'var(--color-bear)'
            : 'var(--color-danger)',
        }}
      />
      <span className="score-bar__label">{score.toFixed(0)}</span>
    </div>
  )
}

function SignalBadge({ recommendation }: { recommendation: string }) {
  const rec = recommendation.toLowerCase()
  let cls = 'badge-neutral'
  if (rec.includes('buy') || rec.includes('strong')) cls = 'badge-bull'
  else if (rec.includes('sell') || rec.includes('avoid')) cls = 'badge-bear'

  return <span className={`badge ${cls}`}>{recommendation}</span>
}

function SkeletonRow() {
  return (
    <tr>
      <td><div className="skeleton" style={{ height: 14, width: 24 }} /></td>
      <td><div className="skeleton" style={{ height: 14, width: 80 }} /></td>
      <td><div className="skeleton" style={{ height: 14, width: 120 }} /></td>
      <td><div className="skeleton" style={{ height: 14, width: 50 }} /></td>
    </tr>
  )
}

export default function StockTable({ stocks, loading, title, flag }: Props) {
  return (
    <div className="stock-table-card card">
      <div className="stock-table-card__header">
        <span className="stock-table-card__flag">{flag}</span>
        <h3 style={{ fontFamily: 'var(--font-display)', fontSize: 'var(--text-base)', fontWeight: 600 }}>
          {title}
        </h3>
      </div>
      <div className="table-responsive">
        <table className="data-table">
          <thead>
            <tr>
              <th style={{ width: '36px', textAlign: 'center' }}>#</th>
              <th>Symbol</th>
              <th>Composite Score</th>
              <th>Signal</th>
            </tr>
          </thead>
          <tbody>
            {loading
              ? Array.from({ length: 5 }).map((_, i) => <SkeletonRow key={i} />)
              : stocks.slice(0, 10).map((s, idx) => (
                <tr key={s.symbol}>
                  <td style={{ textAlign: 'center', color: 'var(--color-text-3)', fontSize: 'var(--text-xs)', fontWeight: 600 }}>
                    {s.rank ?? idx + 1}
                  </td>
                  <td style={{ fontWeight: 600, fontFamily: 'var(--font-display)', fontSize: 'var(--text-sm)' }}>
                    {s.symbol.replace('.NS', '').replace('.BO', '')}
                  </td>
                  <td><ScoreBar score={s.composite_score} /></td>
                  <td><SignalBadge recommendation={s.recommendation} /></td>
                </tr>
              ))
            }
            {!loading && stocks.length === 0 && (
              <tr>
                <td colSpan={4} style={{ textAlign: 'center', color: 'var(--color-text-3)', padding: 'var(--space-6) 0' }}>
                  No data available
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

