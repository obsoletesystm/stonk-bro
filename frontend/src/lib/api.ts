import axios from 'axios'

export const API_BASE_URL = import.meta.env.VITE_API_URL || '/api/v1'

export const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
})

// Health check
export const getHealth = () => api.get('/health/detailed')

// Portfolio endpoints
// Paths end in a slash where the API's list routes do: without it FastAPI answers with a redirect
export const getPortfolios = () => api.get('/portfolio/')
export const getPortfolio = (id: number) => api.get(`/portfolio/${id}`)
export const getPortfolioPerformance = (id: number) => api.get(`/portfolio/${id}/performance`)
export const getDividendShares = (symbol: string, exDate: string) =>
  api.get(`/portfolio/dividend-shares/${encodeURIComponent(symbol)}`, { params: { ex_date: exDate } })
export const createPortfolio = (data: { name: string; description?: string }) =>
  api.post('/portfolio/', data)
export const updatePortfolio = (id: number, data: any) => api.put(`/portfolio/${id}`, data)
export const deletePortfolio = (id: number) => api.delete(`/portfolio/${id}`)

// Holdings endpoints
export const createHolding = (portfolioId: number, data: any) =>
  api.post(`/portfolio/${portfolioId}/holdings`, data)
export const importWealthsimple = (portfolioId: number, csvText: string, dryRun: boolean) =>
  api.post(`/portfolio/${portfolioId}/import/wealthsimple`, { csv_text: csvText, dry_run: dryRun })
export const updateHolding = (holdingId: number, data: any) =>
  api.put(`/portfolio/holdings/${holdingId}`, data)
export const deleteHolding = (holdingId: number) => api.delete(`/portfolio/holdings/${holdingId}`)

// Stock endpoints
export const searchStocks = (query: string) => api.get(`/stocks/search/${query}`)
export const getStockQuote = (symbol: string) => api.get(`/stocks/quote/${symbol}`)
// A day or a week at the default 1-day interval is one point or five, too few for a line
const HISTORY_INTERVAL: Record<string, string> = { '1d': '5m', '5d': '30m' }
export const getStockHistory = (symbol: string, period = '1mo') =>
  api.get(`/stocks/history/${symbol}`, {
    params: { period, interval: HISTORY_INTERVAL[period] ?? '1d' },
  })
export const getStockPrediction = (symbol: string) => api.get(`/ml/${symbol}/predict`)
export const getPredictionScorecard = (symbol: string) => api.get('/ml/scorecard', { params: { symbol } })
export const trainModel = (symbol: string) => api.post(`/ml/${symbol}/train`, { symbol })
export const getTrainingStatus = (taskId: string) => api.get(`/ml/train/${taskId}`)

// Alert endpoints
export const getAlerts = () => api.get('/alerts/')
export const updateAlert = (id: number, data: any) => api.put(`/alerts/${id}`, data)
export const createAlert = (data: any) => api.post('/alerts/', data)
export const deleteAlert = (id: number) => api.delete(`/alerts/${id}`)
export const getRecommendations = () => api.get('/alerts/recommendations')
export const dismissRecommendation = (key: { symbol: string; condition: string }) =>
  api.post('/alerts/recommendations/dismiss', key)
export const getNotifications = () => api.get('/notifications')
export const markNotificationsRead = (newest: { up_to?: number; news_up_to?: number }) =>
  api.post('/notifications/read', newest)
export const muteNewsNotices = (symbol: string) => api.post('/notifications/mute', { symbol })
export const unmuteNewsNotices = (symbol: string) => api.delete(`/notifications/mute/${encodeURIComponent(symbol)}`)
export const getAlertHistory = (id: number) => api.get(`/alerts/${id}/history`)

// News endpoints
export const getNews = (params?: any) => api.get('/news/articles', { params })
export const getWatchScorecard = () => api.get('/watch/scorecard')
// A limit left out (null) is not sent: the scan's own limit applies
export const getWatch = (maxPrice: number | null, minVolume: number | null) =>
  api.get('/watch', { params: { max_price: maxPrice ?? undefined, min_volume: minVolume ?? undefined, limit: 60 } })
export const getTrending = (windowHours: number, limit = 5) =>
  api.get('/news/trending', { params: { window_hours: windowHours, limit } })
export const getNewsStats = (symbol?: string) => api.get('/news/stats', { params: { symbol: symbol || undefined } })
export const getNewsSentiment = (symbol: string) => api.get(`/news/${symbol}/sentiment`)

// News collection runs
export const getCollectionRuns = () => api.get('/collection/runs')
export const startCollection = () => api.post('/collection/run')
export const getNewsSources = () => api.get('/collection/sources')
export const switchNewsSource = (id: number, isActive: boolean) => api.patch(`/collection/sources/${id}`, { is_active: isActive })

// Company name to ticker links proposed by Ollama, waiting for a human to approve them
export type AliasStatus = 'pending' | 'approved' | 'rejected'
export const getAliases = (status: AliasStatus) =>
  api.get('/company-aliases/', { params: { status, limit: 500 } })
export const approveAlias = (id: number, symbol?: string) =>
  api.post(`/company-aliases/${id}/approve`, symbol ? { symbol } : {})
export const rejectAlias = (id: number) => api.post(`/company-aliases/${id}/reject`)

// TFSA: room comes from the deposits and withdrawals saved on your TFSA portfolios
export const getTFSARoom = () => api.get('/tfsa/room')
export const getCashMovements = (portfolioId: number) => api.get(`/portfolio/${portfolioId}/cash-movements`)
export const addCashMovement = (portfolioId: number, data: any) =>
  api.post(`/portfolio/${portfolioId}/cash-movements`, data)
export const deleteCashMovement = (id: number) => api.delete(`/portfolio/cash-movements/${id}`)

export const sendTestNotification = () => api.post('/alerts/test-notification')

// The server's message for a failed request (e.g. "Holding for AAPL already exists"), else the fallback
export const errorDetail = (error: unknown, fallback: string): string => {
  const detail = (error as any)?.response?.data?.detail
  return typeof detail === 'string' ? detail : fallback
}

export default api
