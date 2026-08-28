import { apiClient } from './client'

export interface StockEntry {
  symbol: string
  composite_score: number
  rank: number
  recommendation: string
}

export interface StockListResponse {
  stocks: StockEntry[]
  total_count: number
}

export interface TopStocksParams {
  market: 'india' | 'india_top' | 'india_emerging' | 'us' | 'us_top' | 'us_emerging' | 'emerging'
  limit?: number
}

export async function fetchTopStocks(params: TopStocksParams): Promise<StockListResponse> {
  const res = await apiClient.get<StockListResponse>('/api/v1/stocks/top', {
    params: { market: params.market, limit: params.limit ?? 10 },
  })
  return res.data
}

export async function fetchAllStocks(topN = 50): Promise<StockListResponse> {
  const res = await apiClient.get<StockListResponse>('/api/v1/stocks', {
    params: { top_n: topN },
  })
  return res.data
}
