import { useState } from 'react'
import { useParams, useNavigate, useLocation } from 'react-router-dom'
import { useQuery, useQueries } from '@tanstack/react-query'
import {
  ArrowLeft,
  TrendingUp,
  TrendingDown,
  DollarSign,
  Activity,
  Building2,
  Percent,
  Plus,
  Bell,
  Target,
  Newspaper,
  CalendarDays,
} from 'lucide-react'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import Card from '../components/Card'
import StatCard from '../components/StatCard'
import Term from '../components/Term'
import Loader from '../components/Loader'
import TrainModel from '../components/TrainModel'
import AskStock from '../components/AskStock'
import PredictionRecord from '../components/PredictionRecord'
import CreateAlertModal from '../components/CreateAlertModal'
import AddHoldingModal from '../components/AddHoldingModal'
import { sentimentKind } from '../lib/sentiment'
import { getStockQuote, getStockHistory, getStockPrediction, getNewsSentiment, getPortfolios, getPortfolioPerformance, getDividendShares } from '../lib/api'
import type { StockQuote, Prediction, SentimentSummary, Portfolio } from '../types'
import { format, parseISO } from 'date-fns'
import { currencyOf, money, price, pricesUpdated } from '../lib/format'

const day = (iso: string) => format(parseISO(iso), 'MMM d, yyyy')

export default function StockDetails() {
  const { symbol } = useParams<{ symbol: string }>()
  const navigate = useNavigate()
  // 'default' is the first page of the visit: there is nothing of ours to go back to
  const cameFromApp = useLocation().key !== 'default'
  const goBack = () => (cameFromApp ? navigate(-1) : navigate('/search'))
  const [period, setPeriod] = useState('1mo')
  const [isAlertModalOpen, setIsAlertModalOpen] = useState(false)
  const [isAddHoldingModalOpen, setIsAddHoldingModalOpen] = useState(false)

  const { data: quoteData, isLoading: isLoadingQuote } = useQuery({
    queryKey: ['stock-quote', symbol],
    queryFn: async () => {
      if (!symbol) return null
      const res = await getStockQuote(symbol)
      return res.data
    },
    enabled: !!symbol,
    refetchInterval: 60_000, // keeps the price current; pauses while the tab is hidden
  })

  // What you held before the ex-date is what the dividend pays on
  const exDate = quoteData?.ex_dividend_date
  const { data: dividendShares } = useQuery({
    queryKey: ['dividend-shares', symbol, exDate],
    queryFn: async () => (await getDividendShares(symbol!, exDate!)).data.shares as number,
    enabled: !!symbol && !!exDate,
  })

  const { data: historyData, isLoading: isLoadingHistory } = useQuery({
    queryKey: ['stock-history', symbol, period],
    queryFn: async () => {
      if (!symbol) return []
      const res = await getStockHistory(symbol, period)
      return res.data.data
    },
    enabled: !!symbol,
  })

  const { data: predictionData, isLoading: isLoadingPrediction, error: predictionError } = useQuery({
    queryKey: ['stock-prediction', symbol],
    queryFn: async () => {
      if (!symbol) return null
      const res = await getStockPrediction(symbol)
      return res.data
    },
    enabled: !!symbol,
    retry: false, // a 404 means no model is trained for this stock, not a glitch
  })

  const { data: sentimentData, isLoading: isLoadingSentiment } = useQuery({
    queryKey: ['news-sentiment', symbol],
    queryFn: async () => {
      if (!symbol) return null
      const res = await getNewsSentiment(symbol)
      return res.data
    },
    enabled: !!symbol,
  })

  const { data: portfoliosData } = useQuery({
    queryKey: ['portfolios'],
    queryFn: async () => (await getPortfolios()).data,
  })
  const portfolios = (portfoliosData as Portfolio[] | undefined) || []
  const portfolioId: number | undefined = portfolios[0]?.id
  // Only a holding can be trained: its prices are fetched daily, so its prediction does not go stale
  const holdingQueries = useQueries({
    queries: portfolios.map((p) => ({
      queryKey: ['portfolio-performance', p.id],
      queryFn: async () => (await getPortfolioPerformance(p.id)).data,
    })),
  })
  const held = holdingQueries.some((q) =>
    (q.data as { holdings: { symbol: string }[] } | undefined)?.holdings.some((h) => h.symbol === symbol?.toUpperCase()),
  )

  const quote: StockQuote | null = quoteData || null
  const history: any[] = historyData || []
  const prediction: Prediction | null = predictionData || null
  const sentiment: SentimentSummary | null = sentimentData || null

  const untrained = held && (predictionError as { response?: { status?: number } } | null)?.response?.status === 404
  const showPrediction = isLoadingPrediction || !!prediction || untrained

  if (!symbol) {
    return (
      <div className="p-8">
        <p className="text-gray-600">Invalid stock symbol</p>
      </div>
    )
  }

  if (isLoadingQuote) return <Loader />

  if (!quote) {
    return (
      <div className="p-8">
        <button
          onClick={goBack}
          className="mb-6 inline-flex items-center space-x-2 text-primary-600 hover:text-primary-700"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Back</span>
        </button>
        <div className="text-center py-12">
          <p className="text-gray-600">Unable to load stock data for {symbol}</p>
        </div>
      </div>
    )
  }

  const today = format(new Date(), 'yyyy-MM-dd')

  const chartData = history.map((item) => ({
    date: format(
      new Date(item.timestamp),
      period === '1d' ? 'h:mm a' : period === '5d' ? 'MMM d ha' : 'MMM d'
    ),
    price: item.close,
  }))

  // No articles means no sentiment, not a neutral or negative one
  const getSentimentLabel = (score: number, articles: number) => {
    const kind = articles === 0 ? 'unknown' : sentimentKind(score)
    if (kind === 'positive') return { label: 'Positive', color: 'text-green-600', bg: 'bg-green-100' }
    if (kind === 'negative') return { label: 'Negative', color: 'text-red-600', bg: 'bg-red-100' }
    if (kind === 'neutral') return { label: 'Neutral', color: 'text-gray-600', bg: 'bg-gray-100' }
    return { label: 'No news', color: 'text-gray-600', bg: 'bg-gray-100' }
  }

  return (
    <div className="p-8">
      {/* Back Button */}
      <button
        onClick={goBack}
        className="mb-6 inline-flex items-center space-x-2 text-primary-600 hover:text-primary-700"
      >
        <ArrowLeft className="w-4 h-4" />
        <span>Back</span>
      </button>

      {/* Stock Header */}
      <div className="mb-8">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="text-4xl font-bold text-gray-900">{symbol}</h1>
            <p className="text-xl text-gray-600 mt-2">{quote.name}</p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <button
              onClick={() => (portfolioId ? setIsAddHoldingModalOpen(true) : navigate('/portfolio'))}
              title={portfolioId ? undefined : 'Create a portfolio first'}
              className="px-4 py-2 bg-white border border-gray-300 text-gray-700 rounded-lg font-medium hover:bg-gray-50 transition-colors inline-flex items-center space-x-2"
            >
              <Plus className="w-4 h-4" />
              <span>Add to Portfolio</span>
            </button>
            <button
              onClick={() => setIsAlertModalOpen(true)}
              className="px-4 py-2 bg-primary-600 text-white rounded-lg font-medium hover:bg-primary-700 transition-colors inline-flex items-center space-x-2"
            >
              <Bell className="w-4 h-4" />
              <span>Create Alert</span>
            </button>
          </div>
        </div>

        {/* Price Info */}
        <div className="mt-6 flex flex-wrap items-end gap-x-4">
          <div className="text-5xl font-bold text-gray-900">
            ${quote.price.toFixed(2)} <span className="text-2xl font-semibold text-gray-500">{currencyOf(symbol)}</span>
          </div>
          <div className="flex items-center pb-2">
            {quote.change >= 0 ? (
              <TrendingUp className="w-6 h-6 text-green-600 mr-2" />
            ) : (
              <TrendingDown className="w-6 h-6 text-red-600 mr-2" />
            )}
            <span
              className={`text-2xl font-semibold ${
                quote.change >= 0 ? 'text-green-600' : 'text-red-600'
              }`}
            >
              {quote.change >= 0 ? '+' : ''}
              {quote.change.toFixed(2)} ({quote.change >= 0 ? '+' : ''}
              {quote.change_percent.toFixed(2)}%)
            </span>
          </div>
        </div>
        {quote.fetched_at && <p className="text-sm text-gray-500 mt-2">{pricesUpdated(quote.fetched_at)}</p>}
      </div>

      {/* Key Metrics */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-6 mb-8">
        <StatCard label="Volume" term="volume" value={quote.volume.toLocaleString()} icon={Activity} valueClassName="text-xl font-bold text-gray-900 mt-1" />

        {quote.market_cap ? (
          <StatCard label="Market Cap" term="marketCap" value={<>${(quote.market_cap / 1e9).toFixed(2)}B {currencyOf(symbol)}</>} icon={Building2} valueClassName="text-xl font-bold text-gray-900 mt-1" />
        ) : null}

        {quote.pe_ratio ? (
          <StatCard label="P/E Ratio" term="peRatio" value={quote.pe_ratio.toFixed(2)} icon={DollarSign} valueClassName="text-xl font-bold text-gray-900 mt-1" />
        ) : null}

        {quote.dividend_yield ? (
          <StatCard label="Dividend Yield" term="dividendYield" value={<>{(quote.dividend_yield * 100).toFixed(2)}%</>} icon={Percent} valueClassName="text-xl font-bold text-gray-900 mt-1" />
        ) : null}

        {quote.ex_dividend_date ? (
          <StatCard label="Ex-Dividend Date" term="exDividend" value={day(quote.ex_dividend_date)} icon={CalendarDays} valueClassName="text-xl font-bold text-gray-900 mt-1">
            <p className="text-sm text-gray-500 mt-1">
              {quote.last_dividend ? `$${quote.last_dividend} ${currencyOf(symbol)} a share` : null}
              {quote.last_dividend && quote.dividend_pay_date ? ' · ' : null}
              {quote.dividend_pay_date ? `${quote.dividend_pay_date <= today ? 'Paid' : 'Pays'} ${day(quote.dividend_pay_date)}` : null}
            </p>
            {quote.last_dividend && dividendShares ? (
              <p className="text-sm font-medium text-gray-700 mt-1">
                Your estimate: {money(dividendShares * quote.last_dividend)} {currencyOf(symbol)} on {Number(dividendShares.toFixed(4))} shares
              </p>
            ) : null}
          </StatCard>
        ) : null}
      </div>

      <div className={`grid grid-cols-1 gap-8 mb-8 ${showPrediction ? 'lg:grid-cols-3' : ''}`}>
        {/* Price Chart */}
        <div className={showPrediction ? 'lg:col-span-2' : ''}>
          <Card title="Price History">
            {/* Period Selector */}
            <div className="mb-6 flex items-center space-x-2">
              {['1d', '5d', '1mo', '3mo', '6mo', '1y'].map((p) => (
                <button
                  key={p}
                  onClick={() => setPeriod(p)}
                  className={`px-3 py-1 rounded text-sm font-medium transition-colors ${
                    period === p
                      ? 'bg-primary-600 text-white'
                      : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
                  }`}
                >
                  {p.toUpperCase()}
                </button>
              ))}
            </div>

            {isLoadingHistory ? (
              <div className="py-12">
                <Loader />
              </div>
            ) : chartData.length > 0 ? (
              <ResponsiveContainer width="100%" height={300}>
                <LineChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
                  <XAxis
                    dataKey="date"
                    stroke="#9ca3af"
                    style={{ fontSize: '12px' }}
                  />
                  <YAxis
                    stroke="#9ca3af"
                    style={{ fontSize: '12px' }}
                    domain={['auto', 'auto']}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#fff',
                      border: '1px solid #e5e7eb',
                      borderRadius: '8px',
                    }}
                    formatter={(value: any) => [price(value, symbol), 'Price']}
                  />
                  <Line
                    type="monotone"
                    dataKey="price"
                    stroke="#2563eb"
                    strokeWidth={2}
                    dot={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <div className="text-center py-12">
                <p className="text-gray-500">No historical data available</p>
              </div>
            )}
          </Card>
        </div>

        {/* AI Predictions: shown when a model has produced one, or a holding has none yet */}
        {showPrediction && (
        <div>
          <Card title="AI Prediction" action={<Term name="prediction" />}>
            {isLoadingPrediction ? (
              <div className="py-12">
                <Loader />
              </div>
            ) : prediction && prediction.model_metadata?.beats_baseline !== true ? (
              <p className="py-6 text-sm text-gray-600">
                The {prediction.model_type} model for this stock is not clearly better than guessing that the price
                will not change, so its prediction is not shown.
              </p>
            ) : prediction ? (
              <div className="space-y-4">
                <div className="text-center p-6 bg-gradient-to-br from-primary-50 to-primary-100 rounded-lg">
                  <div className="flex items-center justify-center mb-2">
                    <Target className="w-6 h-6 text-primary-600 mr-2" />
                    <span className="text-sm font-medium text-primary-900">
                      {prediction.model_type}
                    </span>
                  </div>
                  {prediction.predicted_price !== undefined && (
                    <p className="text-3xl font-bold text-primary-900">
                      {price(prediction.predicted_price, symbol)}
                    </p>
                  )}
                  <p className="text-sm text-primary-700 mt-1">
                    in {prediction.horizon} day{prediction.horizon === 1 ? '' : 's'}
                  </p>
                </div>

                {prediction.direction && (
                  <div className="flex items-center justify-between">
                    <span className="text-sm text-gray-600">Direction</span>
                    <span className="text-sm font-semibold text-gray-900 capitalize">
                      {prediction.direction}
                    </span>
                  </div>
                )}

                {prediction.confidence !== undefined && (
                  <div className="flex items-center justify-between">
                    <span className="text-sm text-gray-600">Confidence</span>
                    <span className="text-sm font-semibold text-gray-900">
                      {(prediction.confidence * 100).toFixed(1)}%
                    </span>
                  </div>
                )}

                {prediction.predicted_price !== undefined && (
                  <div className="pt-4 border-t border-gray-200">
                    <div className="flex items-center justify-between">
                      <span className="text-sm text-gray-600">Potential Change</span>
                      <span
                        className={`text-sm font-semibold ${
                          prediction.predicted_price >= quote.price ? 'text-green-600' : 'text-red-600'
                        }`}
                      >
                        {prediction.predicted_price >= quote.price ? '+' : ''}
                        {(((prediction.predicted_price - quote.price) / quote.price) * 100).toFixed(2)}%
                      </span>
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <TrainModel key={symbol} symbol={symbol} />
            )}
            {symbol && <PredictionRecord symbol={symbol} />}
          </Card>
        </div>
        )}
      </div>

      {/* News & Sentiment */}
      <Card title="News & Sentiment">
        {isLoadingSentiment ? (
          <div className="py-12">
            <Loader />
          </div>
        ) : sentiment && sentiment.total_articles > 0 ? (
          <div>
            <div className="grid grid-cols-1 md:grid-cols-4 gap-6 mb-6">
              <div className="text-center p-4 bg-gray-50 rounded-lg">
                <Newspaper className="w-8 h-8 text-gray-600 mx-auto mb-2" />
                <p className="text-2xl font-bold text-gray-900">{sentiment.total_articles}</p>
                <p className="text-sm text-gray-600">Total Articles</p>
              </div>

              <div className="text-center p-4 bg-green-50 rounded-lg">
                <TrendingUp className="w-8 h-8 text-green-600 mx-auto mb-2" />
                <p className="text-2xl font-bold text-green-900">{sentiment.positive_count}</p>
                <p className="text-sm text-green-700">Positive</p>
              </div>

              <div className="text-center p-4 bg-gray-50 rounded-lg">
                <Activity className="w-8 h-8 text-gray-600 mx-auto mb-2" />
                <p className="text-2xl font-bold text-gray-900">{sentiment.neutral_count}</p>
                <p className="text-sm text-gray-600">Neutral</p>
              </div>

              <div className="text-center p-4 bg-red-50 rounded-lg">
                <TrendingDown className="w-8 h-8 text-red-600 mx-auto mb-2" />
                <p className="text-2xl font-bold text-red-900">{sentiment.negative_count}</p>
                <p className="text-sm text-red-700">Negative</p>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-4 p-6 bg-gradient-to-r from-gray-50 to-white rounded-lg border border-gray-200">
              <div>
                <p className="text-sm font-medium text-gray-600 mb-1">
                  Average Sentiment
                  <Term name="sentiment" />
                </p>
                <div className="flex items-center space-x-3">
                  <span className="text-3xl font-bold text-gray-900">
                    {sentiment.avg_sentiment.toFixed(3)}
                  </span>
                  <span
                    className={`px-3 py-1 rounded-full text-sm font-medium ${
                      getSentimentLabel(sentiment.avg_sentiment, sentiment.total_articles).bg
                    } ${getSentimentLabel(sentiment.avg_sentiment, sentiment.total_articles).color}`}
                  >
                    {getSentimentLabel(sentiment.avg_sentiment, sentiment.total_articles).label}
                  </span>
                </div>
              </div>
              {sentiment.sentiment_trend && (
                <div className="text-right">
                  <p className="text-sm font-medium text-gray-600 mb-1">Trend</p>
                  <p className="text-lg font-semibold text-gray-900 capitalize">
                    {sentiment.sentiment_trend}
                  </p>
                </div>
              )}
            </div>
          </div>
        ) : (
          <div className="text-center py-12">
            <Newspaper className="w-12 h-12 text-gray-400 mx-auto mb-3" />
            <p className="text-gray-500 text-sm">
              {sentiment ? 'No news for this stock yet' : 'No sentiment data available'}
            </p>
          </div>
        )}
      </Card>

      {symbol && (
        <div className="mt-6">
          <AskStock key={symbol} symbol={symbol} />
        </div>
      )}

      {/* Modals */}
      <CreateAlertModal isOpen={isAlertModalOpen} onClose={() => setIsAlertModalOpen(false)} symbol={symbol} />

      {portfolioId && (
        <AddHoldingModal
          isOpen={isAddHoldingModalOpen}
          onClose={() => setIsAddHoldingModalOpen(false)}
          portfolioId={portfolioId}
          portfolios={portfolios}
          symbol={symbol}
          price={quote?.price}
        />
      )}
    </div>
  )
}
