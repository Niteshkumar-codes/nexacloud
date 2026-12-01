/**
 * Axios-based API client. All requests go through here.
 * Base URL is proxied via vite.config.ts in development.
 */
import axios from 'axios'
import { useAuthStore } from '@/store/authStore'

const api = axios.create({
  baseURL: '/api/v1',
  headers: { 'Content-Type': 'application/json' },
})

// ── Attach JWT on every request ───────────────────────────────────────────────
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('access_token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

const AUTH_SKIP_REFRESH = ['/auth/login', '/auth/register', '/auth/refresh']

// ── Auto-refresh on 401 ───────────────────────────────────────────────────────
api.interceptors.response.use(
  (res) => res,
  async (err) => {
    const original = err.config
    const reqUrl: string = original?.url ?? ''
    const isAuthEndpoint = AUTH_SKIP_REFRESH.some((path) => reqUrl.includes(path))

    if (err.response?.status === 401 && !original?._retry && !isAuthEndpoint) {
      original._retry = true
      const refreshToken = localStorage.getItem('refresh_token')
      if (refreshToken) {
        try {
          const { data } = await axios.post('/api/v1/auth/refresh', {
            refresh_token: refreshToken,
          })
          useAuthStore.getState().setTokens(data.access_token, data.refresh_token)
          original.headers.Authorization = `Bearer ${data.access_token}`
          return api(original)
        } catch {
          useAuthStore.getState().logout()
          window.location.href = '/login'
        }
      } else {
        useAuthStore.getState().logout()
        window.location.href = '/login'
      }
    }
    return Promise.reject(err)
  }
)

export default api

// ── Typed API helpers ─────────────────────────────────────────────────────────

export const authApi = {
  register: (data: { email: string; full_name: string; password: string }) =>
    api.post('/auth/register', data),
  login: (data: { email: string; password: string }) =>
    api.post<{ access_token: string; refresh_token: string; token_type: string; expires_in: number }>(
      '/auth/login', data
    ),
  me: () => api.get('/auth/me'),
  logout: (refresh_token: string) => api.post('/auth/logout', { refresh_token }),
}

export const orgApi = {
  list: () => api.get('/organizations'),
  create: (data: { name: string; slug: string; description?: string }) =>
    api.post('/organizations', data),
  get: (id: string) => api.get(`/organizations/${id}`),
  listServices: (orgId: string) => api.get(`/organizations/${orgId}/services`),
  createService: (orgId: string, data: { name: string; slug: string; description?: string }) =>
    api.post(`/organizations/${orgId}/services`, data),
  rotateKey: (orgId: string, serviceId: string) =>
    api.post(`/organizations/${orgId}/services/${serviceId}/rotate-key`),
}

export const logApi = {
  list: (serviceId: string, params?: { level?: string; page?: number; page_size?: number }) =>
    api.get('/logs', { params: { service_id: serviceId, ...params } }),
}

export const incidentApi = {
  list: (serviceId: string, params?: { status?: string; severity?: string; page?: number }) =>
    api.get('/incidents', { params: { service_id: serviceId, ...params } }),
  get: (id: string) => api.get(`/incidents/${id}`),
  update: (id: string, data: { status?: string; severity?: string; description?: string }) =>
    api.patch(`/incidents/${id}`, data),
  analyze: (id: string) =>
    api.post<AIAnalysis>(`/incidents/${id}/analyze`),
}

export const knowledgeApi = {
  status: () => api.get('/knowledge/status'),
  ingestText: (text: string, source: string) =>
    api.post('/knowledge/ingest', { text, source }),
  query: (query: string, top_k = 5) =>
    api.post('/knowledge/query', { query, top_k }),
}

export interface AIAnalysis {
  incident_summary: string
  probable_root_causes: Array<{
    hypothesis: string
    confidence: 'high' | 'medium' | 'low'
    supporting_evidence: string[]
  }>
  supporting_evidence: string[]
  confidence: 'high' | 'medium' | 'low'
  suggested_remediation: string[]
  investigation_steps: string[]
  limitations: string[]
  analyzed_at: string
  model_used: string
  log_count_analyzed: number
}
