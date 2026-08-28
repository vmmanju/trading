import { apiClient } from './client'

export interface IndexSignal {
  signal: string         // "CALL (UP)" | "PUT (DOWN)" | "UNDECIDED"
  call_score: number
  put_score: number
  confidence: string     // "HIGH" | "MEDIUM-HIGH" | "MEDIUM-LOW" | "LOW" | "NO TRADE"
  margin: number
  no_trade_reason?: string | null
}

export interface PredictionResponse {
  date: string
  updated_at: string
  is_weekend: boolean
  model_type?: string
  nifty50: IndexSignal | null
  banknifty: IndexSignal | null
  finnifty?: IndexSignal | null
  midcap: IndexSignal | null
  sensex: IndexSignal | null
}

export async function fetchTodayPrediction(modelType: 'analytical' | 'ml' = 'analytical'): Promise<PredictionResponse> {
  const res = await apiClient.get<PredictionResponse>('/api/v1/predictions/today', {
    params: { model_type: modelType },
  })
  return res.data
}

export async function fetchTomorrowPrediction(): Promise<PredictionResponse> {
  const res = await apiClient.get<PredictionResponse>('/api/v1/predictions/tomorrow')
  return res.data
}
