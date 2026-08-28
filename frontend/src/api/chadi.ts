import { apiClient } from './client'

export interface ChadiRegisterRequest {
  phone_number: string
  user_id?: number
}

export interface ChadiRegisterResponse {
  status: 'connected' | 'pending' | 'error'
  message: string
  phone_number: string
}

export async function registerPhone(phone: string): Promise<ChadiRegisterResponse> {
  const res = await apiClient.post<ChadiRegisterResponse>('/api/v1/chadi/register', {
    phone_number: phone,
  })
  return res.data
}

export async function getChadiStatus(): Promise<ChadiRegisterResponse | null> {
  try {
    const res = await apiClient.get<ChadiRegisterResponse>('/api/v1/chadi/status')
    return res.data
  } catch {
    return null
  }
}
