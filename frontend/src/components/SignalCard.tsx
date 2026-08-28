/**
 * SignalCard — options direction signal display (today or tomorrow).
 */

import { PredictionResponse, IndexSignal } from '../api/predictions'
import './SignalCard.css'

interface Props {
  title: string
  subtitle: string
  prediction: PredictionResponse | null | undefined
  loading?: boolean
}

function ConfidencePill({
  confidence,
  reason,
  showTooltip = false,
}: {
  confidence: string
  reason?: string | null
  showTooltip?: boolean
}) {
  const conf = confidence.toUpperCase()
  let cls = 'badge-neutral'
  if (conf === 'HIGH') cls = 'badge-bull'
  else if (conf === 'MEDIUM-HIGH' || conf === 'MEDIUM') cls = 'badge-bull'
  else if (conf === 'LOW' || conf === 'NO TRADE' || conf === 'NO_TRADE') cls = 'badge-bear'

  const isNoTrade = conf === 'NO TRADE' || conf === 'NO_TRADE'
  const tooltipText = reason || (isNoTrade ? 'Trade suppressed: Score margin below threshold or S&R risk filter' : null)

  if (showTooltip && tooltipText) {
    return (
      <div className="tooltip-wrapper">
        <span className={`badge ${cls} badge--help`}>
          {confidence}
          <span className="badge__info-icon">ⓘ</span>
        </span>
        <div className="tooltip-box">
          <div style={{ color: 'var(--color-bear)', fontWeight: 600, marginBottom: '2px' }}>
            No Trade Rationale
          </div>
          {tooltipText}
        </div>
      </div>
    )
  }


  return <span className={`badge ${cls}`}>{confidence}</span>
}

function IndexSignalRow({
  name,
  sig,
  isAnalytical,
}: {
  name: string
  sig: IndexSignal | null | undefined
  isAnalytical?: boolean
}) {
  if (!sig) return null
  const isNoTradeSig = sig.signal === 'NO_TRADE' || sig.signal === 'NO TRADE' || sig.signal === 'UNDECIDED' || sig.confidence === 'NO TRADE' || sig.confidence === 'NO_TRADE'

  let isCall = false
  let isPut = false

  if (!isNoTradeSig) {
    isCall = sig.signal.includes('CALL') || sig.signal.includes('UP')
    isPut = sig.signal.includes('PUT') || sig.signal.includes('DOWN')
    // Fallback if signal string doesn't contain CALL/PUT
    if (!isCall && !isPut) {
      isCall = sig.call_score > sig.put_score
      isPut = sig.put_score > sig.call_score
    }
  }

  const callPct = sig.call_score <= 1.0 ? sig.call_score * 100 : sig.call_score
  const putPct = sig.put_score <= 1.0 ? sig.put_score * 100 : sig.put_score

  const marginVal =
    sig.margin !== undefined && !isNaN(sig.margin)
      ? sig.margin < 1.0
        ? sig.margin.toFixed(4)
        : (sig.margin / 100).toFixed(4)
      : Math.abs(sig.call_score - sig.put_score).toFixed(4)

  return (
    <div className="index-row">
      <span className="index-row__name">{name}</span>
      <div className="index-row__signal">
        <span className={isCall ? 'text-bull' : isPut ? 'text-bear' : 'text-muted'} style={{ fontWeight: 600 }}>
          {isCall ? '▲ CALL' : isPut ? '▼ PUT' : '—'}
        </span>
        {isAnalytical ? (
          <>
            <span
              className="badge badge-neutral"
              style={{
                fontFamily: 'monospace',
                fontSize: 'var(--text-xs)',
                letterSpacing: '0.02em',
                padding: '2px 8px',
              }}
            >
              Margin: {marginVal}
            </span>
            <ConfidencePill
              confidence={sig.confidence}
              reason={sig.no_trade_reason}
              showTooltip={true}
            />
          </>
        ) : (
          <>
            <ConfidencePill confidence={sig.confidence} showTooltip={false} />
            <span className="text-dim" style={{ fontSize: 'var(--text-xs)', marginLeft: 'var(--space-1)' }}>
              C: {callPct.toFixed(0)}% | P: {putPct.toFixed(0)}%
            </span>
          </>
        )}
      </div>
    </div>
  )
}


export default function SignalCard({ title, subtitle, prediction, loading }: Props) {
  const isAnalytical =
    (prediction?.model_type === 'analytical' || title.toLowerCase().includes('analytical')) &&
    !title.toLowerCase().includes('tomorrow') &&
    !title.toLowerCase().includes('(ml)')


  return (
    <div className="signal-card card">
      <div className="signal-card__header">
        <div>
          <h3 className="signal-card__title">{title}</h3>
          <p className="signal-card__subtitle">{subtitle}</p>
        </div>
        {prediction && !prediction.is_weekend && (
          <span style={{ fontSize: 'var(--text-xs)', color: 'var(--color-text-3)' }}>
            {prediction.date}
          </span>
        )}
      </div>

      {loading && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
          {[1, 2, 3, 4, 5].map((i) => (
            <div key={i} className="skeleton" style={{ height: 36 }} />
          ))}
        </div>
      )}

      {!loading && prediction?.is_weekend && (
        <div className="signal-card__weekend">
          <span>🗓️</span>
          <span>Market closed on weekends. Next signal on Monday.</span>
        </div>
      )}

      {!loading && prediction && !prediction.is_weekend && (
        <div className="signal-card__body">
          <div className="signal-card__indices">
            <IndexSignalRow name="Nifty 50" sig={prediction.nifty50} isAnalytical={isAnalytical} />
            <IndexSignalRow name="Bank Nifty" sig={prediction.banknifty} isAnalytical={isAnalytical} />
            <IndexSignalRow name="Finnifty" sig={prediction.finnifty} isAnalytical={isAnalytical} />
            <IndexSignalRow name="NSE Midcap" sig={prediction.midcap} isAnalytical={isAnalytical} />
            <IndexSignalRow name="SENSEX" sig={prediction.sensex} isAnalytical={isAnalytical} />
          </div>
        </div>
      )}

      {!loading && !prediction && (
        <div className="signal-card__empty">
          <span className="text-dim">No prediction available yet</span>
        </div>
      )}

      {!loading && prediction && (
        <div className="signal-card__footer">
          <span>Updated: {prediction.updated_at}</span>
        </div>
      )}
    </div>
  )
}

