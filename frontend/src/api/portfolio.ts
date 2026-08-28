import { apiClient } from './client'

export interface PortfolioItem {
  symbol: string
  weight: number
  name?: string
}

export interface UserPortfolio {
  id?: number
  name: string
  symbols: string[]
  weights: Record<string, number>
  strategy: string
}

export async function fetchUserPortfolios(): Promise<UserPortfolio[]> {
  try {
    const res = await apiClient.get<UserPortfolio[]>('/api/v1/portfolio/custom')
    return res.data ?? []
  } catch {
    return []
  }
}

export async function fetchUserPortfolio(userId?: number): Promise<UserPortfolio | null> {
  try {
    const list = await fetchUserPortfolios()
    return list[0] ?? null
  } catch {
    return null
  }
}

export async function saveUserPortfolios(portfolios: UserPortfolio[]): Promise<void> {
  await apiClient.post('/api/v1/portfolio/custom', portfolios)
}

export async function saveUserPortfolio(portfolio: UserPortfolio): Promise<void> {
  await saveUserPortfolios([portfolio])
}


export interface AssistantRequest {
  user_query: string
}

export interface AssistantResponse {
  intent: string
  explanation: string
  functions_called: string[]
  raw_outputs: Record<string, unknown>
}

export async function askAssistant(query: string): Promise<AssistantResponse> {
  const res = await apiClient.post<AssistantResponse>('/api/v1/assistant/query', {
    user_query: query,
  })
  return res.data
}

/* ── Portfolio Tracker & Sales Types ───────────────────────── */

export interface TrackedPosition {
  Symbol: string
  'Invested Amount': number
  Quantity: number
  'Average Cost'?: number | null
  'Current Price'?: number | null
  'Current Amount'?: number | null
  'P&L'?: number | null
  'P&L %'?: number | null
  'Price Date'?: string | null
  'Price Source'?: string | null
}

export interface TrackerSummary {
  total_invested?: number
  total_current?: number
  total_pnl?: number
  total_pnl_pct?: number | null
  priced_positions?: number
  total_positions?: number
  latest_price_date?: string | null
}

export interface TrackerSnapshotResponse {
  positions: TrackedPosition[]
  summary: TrackerSummary
  missing_prices: string[]
}

export interface SaleRecord {
  id?: number
  'Sale ID'?: number
  symbol?: string
  Symbol?: string
  quantity?: number
  Quantity?: number
  total_sale_amount?: number
  'Total Amount'?: number
  realized_pnl?: number
  'Realized P&L'?: number
  sell_date?: string
  'Sell Date'?: string
  'Sale Date'?: string
}


export interface SalesHistoryResponse {
  sales: SaleRecord[]
  total_realized_pnl: number
}

export async function fetchPortfolioTracker(preferLive = false): Promise<TrackerSnapshotResponse> {
  const res = await apiClient.get<TrackerSnapshotResponse>('/api/v1/portfolio/tracker', {
    params: { prefer_live: preferLive },
  })
  return res.data
}

export async function savePortfolioTracker(
  positions: { symbol: string; invested_amount: number; quantity: number }[]
): Promise<TrackerSnapshotResponse> {
  const res = await apiClient.post<TrackerSnapshotResponse>('/api/v1/portfolio/tracker', {
    positions,
  })
  return res.data
}

export async function fetchSalesHistory(): Promise<SalesHistoryResponse> {
  const res = await apiClient.get<SalesHistoryResponse>('/api/v1/portfolio/sales')
  return res.data
}

export async function recordSale(payload: {
  symbol: string
  quantity_sold: number
  total_sale_amount: number
  sell_date?: string
}): Promise<SalesHistoryResponse> {
  const res = await apiClient.post<SalesHistoryResponse>('/api/v1/portfolio/sales', payload)
  return res.data
}

export async function deleteSale(saleId: number): Promise<SalesHistoryResponse> {
  const res = await apiClient.delete<SalesHistoryResponse>(`/api/v1/portfolio/sales/${saleId}`)
  return res.data
}
