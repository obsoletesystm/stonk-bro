export interface Portfolio {
  id: number
  name: string
  description?: string
  is_tfsa: boolean
  birth_year?: number | null
  prior_contributions?: number
  created_at: string
}

export interface PortfolioPerformance {
  portfolio_id: number
  portfolio_name: string
  total_value: number
  total_cost: number
  total_gain_loss: number
  total_gain_loss_percent: number
  holdings_count: number
  currency: string // the totals are in this currency: USD holdings are converted into it
  usd_cad_rate?: number | null
  unconverted_symbols: string[] // USD holdings left out of the totals because no rate was found
  prices_as_of?: string | null // when the oldest price or rate used here was fetched
  holdings: Holding[]
}

export interface Holding {
  id: number
  portfolio_id: number
  symbol: string
  currency?: string // the currency of this row's own prices and values
  shares: number
  average_cost: number
  current_price?: number
  current_value?: number
  total_cost?: number
  gain_loss?: number
  gain_loss_percent?: number
}

export interface StockQuote {
  symbol: string
  name: string
  price: number
  change: number
  change_percent: number
  volume: number
  market_cap?: number | null
  pe_ratio?: number | null
  dividend_yield?: number | null
  ex_dividend_date?: string | null // YYYY-MM-DD of the latest dividend
  dividend_pay_date?: string | null
  last_dividend?: number | null
  fetched_at?: string // when Yahoo answered; absent on an answer cached by an older version
}

export interface WatchStock {
  symbol: string
  name: string | null
  exchange: string | null
  currency: string | null
  price: number
  market_cap: number | null
  avg_volume: number
  rel_volume: number
  change_5d: number | null
  articles: number
  catalysts: string[]
  latest: { title: string; url: string | null; published_at: string | null }[]
  flags: string[]
}

export interface WatchScorecardTotals {
  settled: number
  up: number
  no_quote: number
  share_up: number | null
  average: number | null
  worst: { symbol: string; session_date: string; change: number | null }[]
}

export interface WatchScorecardHorizon extends WatchScorecardTotals {
  days: number
  on_news: WatchScorecardTotals
  no_news: WatchScorecardTotals
}

export interface WatchScorecard {
  picks: number
  first_session: string | null
  with_news_data: number
  horizons: WatchScorecardHorizon[]
}

export interface WatchList {
  scanned_at: string | null
  max_price: number | null
  min_volume: number | null
  stocks: WatchStock[]
}

export interface TrendingStock {
  symbol: string
  name: string | null
  recent: number
  usual: number
  ratio: number
  avg_sentiment: number | null
  sentiment_change: number | null
  label: string
  digest: string | null
  digest_at: string | null
  articles: { id: number; title: string; url: string; source: string; published_at: string }[]
}

export interface Alert {
  id: number
  symbol: string
  condition: string
  threshold_value: number
  status: string
  message?: string
  created_at: string
  triggered_at?: string
}

export interface AlertHistory {
  id: number
  alert_id: number
  triggered_at: string
  price_at_trigger?: number
  sentiment_at_trigger?: number
  articles_count?: number
  trigger_details?: string
  notification_sent: boolean
}

export interface NewsArticle {
  id: number
  title: string
  description: string
  url: string
  published_at: string
  source: string
  symbols: string[]
  sentiment_score?: number | null
  sentiment_label?: string
}

export interface SentimentSummary {
  symbol: string
  avg_sentiment: number
  total_articles: number
  positive_count: number
  neutral_count: number
  negative_count: number
  sentiment_trend?: string
}

export interface Prediction {
  symbol: string
  model_type: string
  horizon: number
  current_price: number
  predicted_price?: number
  predicted_return?: number
  direction?: string
  confidence?: number
  timestamp: string
  model_metadata?: {
    trained_at?: string | null
    test_rmse?: number | null
    test_baseline_rmse?: number | null
    baseline_improvement?: number | null
    beats_baseline?: boolean | null // null: no baseline to compare with
  }
}

export interface CompanyAlias {
  id: number
  alias: string
  symbol: string
  status: 'pending' | 'approved' | 'rejected'
  source: string
  seen_count: number
  created_at?: string
  reviewed_at?: string
}

export interface StockSearchResult {
  symbol: string
  name: string
  exchange: string
  type?: string | null
}

export interface PredictionScorecard {
  logged: number
  measured: number
  direction_right: number | null
  always_up_right: number | null
  rmse: number | null
  no_change_rmse: number | null
}

interface NotificationBase {
  id: number
  symbol: string
  triggered_at: string
  read_at: string | null
}

export interface AlertNotification extends NotificationBase {
  kind: 'alert'
  condition: string
  threshold: number
  price: number | null
}

export interface NewsNotification extends NotificationBase {
  kind: 'news'
  message: string
  digest: string | null
  muted: boolean
}

export type Notification = AlertNotification | NewsNotification

export interface Notifications {
  unread_count: number
  notifications: Notification[]
}

export interface Recommendation {
  symbol: string
  condition: string
  threshold: number
  reason: string
}
