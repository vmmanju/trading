import axios from 'axios'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ||
  (typeof window !== 'undefined' ? '' : 'https://ai-stock-api-50634892143.us-central1.run.app')


export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 120_000,
  headers: {
    'Content-Type': 'application/json',
  },
})



// Request interceptor — attach JWT Bearer token from localStorage
apiClient.interceptors.request.use((config) => {
  try {
    const raw = localStorage.getItem('jooju_session')
    if (raw) {
      const parsed = JSON.parse(raw)
      const token = parsed?.token || (typeof parsed === 'string' ? parsed : null)
      if (token) {
        config.headers.Authorization = `Bearer ${token}`
      }
    }
  } catch (e) {
    console.error('Failed to attach auth token:', e)
  }
  return config
})

// Response interceptor — on 401, clear session and redirect to landing
apiClient.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err.response?.status === 401) {
      localStorage.removeItem('jooju_session')
      if (window.location.pathname !== '/') {
        window.location.href = '/'
      }
    }
    return Promise.reject(err)
  },
)


