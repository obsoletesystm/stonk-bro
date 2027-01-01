import { useQuery, useQueries } from '@tanstack/react-query'
import { TrendingUp, TrendingDown, DollarSign, Bell, Calculator } from 'lucide-react'
import Card from '../components/Card'
import StatCard from '../components/StatCard'
import Term from '../components/Term'
import LoadState from '../components/LoadState'
import { getHealth, getPortfolios, getPortfolioPerformance, getAlerts, getTrending, getTFSARoom } from '../lib/api'
import type { Portfolio, PortfolioPerformance, TrendingStock } from '../types'
import { usePreferences } from '../lib/preferences'
import { Link } from 'react-router-dom'
import { money, pricesUpdated } from '../lib/format'

const SERVICES = [
  ['database', 'Database'],
  ['redis', 'Redis Cache'],
  ['celery', 'Celery Worker'],
  ['ollama', 'Ollama'],
  ['processing', 'News Processing'],
] as const

const WINDOWS = [
  { hours: 24, label: 'Last 24 hours' },
  { hours: 48, label: 'Last 48 hours' },
  { hours: 72, label: 'Last 3 days' },
  { hours: 168, label: 'Last 7 days' },
]

const LABEL_STYLE: Record<string, string> = {
  'Turning positive': 'bg-green-100 text-green-800',
  Positive: 'bg-green-100 text-green-800',
  'Turning negative': 'bg-red-100 text-red-800',
  Negative: 'bg-red-100 text-red-800',
}

function TrendingCard() {
  const [prefs, update] = usePreferences()
  const hours = prefs.trendingWindowHours
  const query = useQuery({
    queryKey: ['trending', hours],
    queryFn: async () => (await getTrending(hours)).data as TrendingStock[],
    refetchInterval: 5 * 60_000,
  })
  const rows = query.data
  return (
    <Card
      title="Trending"
      subtitle="Stocks with more news than usual"
      action={
        <select
          aria-label="Trending window"
          value={hours}
          onChange={(e) => update({ trendingWindowHours: Number(e.target.value) })}
          className="text-sm border border-gray-300 rounded-md px-2 py-1"
        >
          {WINDOWS.map((w) => (
            <option key={w.hours} value={w.hours}>{w.label}</option>
          ))}
        </select>
      }
    >
      {!rows ? (
        <LoadState query={query} />
      ) : rows.length === 0 ? (
        <p className="text-gray-500 text-sm">Nothing is trending. A stock needs 3 or more articles in the window, at twice its usual rate.</p>
      ) : (
        <div className="space-y-3">
          {rows.map((r) => (
            <div key={r.symbol} className="py-2 border-b border-gray-100 last:border-0">
              <div className="flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <Link to={`/stock/${r.symbol}`} className="font-medium text-primary-600 hover:text-primary-700">{r.symbol}</Link>
                  {r.name && <span className="text-sm text-gray-500 ml-2 truncate">{r.name}</span>}
                  <p className="text-sm text-gray-500">{r.recent} articles, {r.ratio}x the usual</p>
                </div>
                <span className={`px-2 py-1 rounded-full text-xs font-medium whitespace-nowrap ${LABEL_STYLE[r.label] ?? 'bg-gray-100 text-gray-800'}`}>
                  {r.label}
                </span>
              </div>
              {r.digest && <p className="text-sm text-gray-800 mt-2">{r.digest}</p>}
              <ul className="mt-1 space-y-0.5">
                {r.articles.slice(0, 2).map((a) => (
                  <li key={a.url} className="text-sm truncate">
                    <a href={a.url} target="_blank" rel="noopener noreferrer" className="text-gray-700 hover:text-primary-700">{a.title}</a>
                  </li>
                ))}
              </ul>
            </div>
          ))}
          {rows.some((r) => r.digest) && (
            <p className="text-xs text-gray-500">Summaries are written by a small local model and can be wrong. Check the articles.</p>
          )}
        </div>
      )}
    </Card>
  )
}

function TfsaRoomCard() {
  // 422 means no birth year is saved yet: something to set up, not a failure
  const query = useQuery({
    queryKey: ['tfsa-room', 'dashboard'],
    queryFn: async () => (await getTFSARoom()).data,
    retry: false,
  })
  const r = query.data
  const unset = (query.error as { response?: { status?: number } } | null)?.response?.status === 422
  return (
    <StatCard label="TFSA Room" term="tfsaRoom" value={r ? money(r.contribution_room) : '-'} icon={Calculator}>
      {unset && <Link to="/settings" className="text-sm text-primary-600">Set your birth year →</Link>}
      {query.isError && !unset && <p className="text-sm text-red-600 mt-1">Could not load</p>}
      {r?.over_contributed_by > 0 && <p className="text-sm text-red-600 mt-1">Over the limit by {money(r.over_contributed_by)}</p>}
      {r?.limits_out_of_date && <p className="text-sm text-yellow-700 mt-1">This year's limit is not counted</p>}
    </StatCard>
  )
}

export default function Dashboard() {
  const healthQuery = useQuery({
    queryKey: ['health'],
    queryFn: async () => {
      const res = await getHealth()
      return res.data
    },
  })

  const portfoliosQuery = useQuery({
    queryKey: ['portfolios'],
    queryFn: async () => {
      const res = await getPortfolios()
      return res.data
    },
  })

  const portfoliosData = portfoliosQuery.data

  const performances = useQueries({
    queries: ((portfoliosData as Portfolio[] | undefined) || []).map((p) => ({
      queryKey: ['portfolio-performance', p.id],
      queryFn: async (): Promise<PortfolioPerformance> => (await getPortfolioPerformance(p.id)).data,
      refetchInterval: 60_000, // keeps prices current; pauses while the tab is hidden
    })),
  })

  const alertsQuery = useQuery({
    queryKey: ['alerts'],
    queryFn: async () => {
      const res = await getAlerts()
      return res.data
    },
  })

  const alertsData = alertsQuery.data
  const alerts = alertsData || []
  // A figure that has not arrived shows "-", never zero
  const totalsKnown = !!portfoliosData && performances.every((q) => q.data)
  const failed = [portfoliosQuery, alertsQuery, ...performances].filter((q) => q.isError && !q.data)

  const perf = performances.flatMap((q) => (q.data ? [q.data] : []))
  const totalValue = perf.reduce((sum, p) => sum + p.total_value, 0)
  const totalCost = perf.reduce((sum, p) => sum + p.total_cost, 0)
  const totalGain = perf.reduce((sum, p) => sum + p.total_gain_loss, 0)
  const totalGainPercent = totalCost > 0 ? (totalGain / totalCost) * 100 : 0
  const holdings = perf.flatMap((p) => p.holdings).sort((a, b) => (b.current_value ?? 0) - (a.current_value ?? 0))
  // Only what needs attention is shown. A failed check says nothing is known to work
  const health = healthQuery.data
  const problems = healthQuery.isError
    ? [['api', 'API', 'unreachable']]
    : health
      ? SERVICES.filter(([key]) => health[key] !== 'healthy').map(([key, name]) => [key, name, health[key] || 'unknown'])
      : []

  // The oldest across portfolios, and none if any portfolio with holdings cannot say
  const priceTimes = perf.filter((p) => p.holdings_count > 0).map((p) => p.prices_as_of)
  const pricesAsOf = totalsKnown && priceTimes.every(Boolean) ? (priceTimes as string[]).sort()[0] : undefined

  const activeAlerts = alerts.filter((a: any) => a.status === 'active').length
  const triggeredAlerts = alerts.filter((a: any) => a.status === 'triggered').length
  // The API returns them in no set order: newest trigger (or creation) first
  const when = (a: any) => new Date(a.triggered_at ?? a.created_at).getTime()
  const recentAlerts = [...alerts].sort((a: any, b: any) => when(b) - when(a)).slice(0, 5)

  return (
    <div className="p-8">
      <div className="mb-8">
        <h1 className="text-3xl font-bold text-gray-900">Dashboard</h1>
        <p className="text-gray-600 mt-2">Welcome back! Here's your portfolio overview.</p>
        {pricesAsOf && <p className="text-sm text-gray-500 mt-1">{pricesUpdated(pricesAsOf)}</p>}
      </div>

      {failed.length > 0 && (
        <p className="text-red-600 mb-4">
          Some figures could not be loaded and show as "-".{' '}
          <button onClick={() => failed.forEach((q) => q.refetch())} className="underline font-medium">
            Try again
          </button>
        </p>
      )}

      {/* Overview Stats */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-8">
        <StatCard label="Total Value" term="totalValue" value={totalsKnown ? money(totalValue) : '-'} icon={DollarSign} />

        <Card>
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm font-medium text-gray-600">
                Total Gain/Loss
                <Term name="gainLoss" />
              </p>
              {totalsKnown ? (
                <>
                  <p className={`text-2xl font-bold mt-1 ${totalGain >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                    {totalGain >= 0 ? '+' : ''}{money(totalGain)}
                  </p>
                  <p className={`text-sm mt-1 ${totalGain >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                    {totalGain >= 0 ? '+' : ''}{totalGainPercent.toFixed(2)}%
                  </p>
                </>
              ) : (
                <p className="text-2xl font-bold text-gray-900 mt-1">-</p>
              )}
            </div>
            {totalsKnown &&
              (totalGain >= 0 ? (
                <TrendingUp className="w-8 h-8 text-green-600" />
              ) : (
                <TrendingDown className="w-8 h-8 text-red-600" />
              ))}
          </div>
        </Card>

        <TfsaRoomCard />

        <StatCard label="Active Alerts" term="alert" value={alertsData ? activeAlerts : '-'} icon={Bell}>
          {triggeredAlerts > 0 && <p className="text-sm text-orange-600 mt-1">{triggeredAlerts} triggered</p>}
        </StatCard>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card
          title="Your Holdings"
          action={
            <Link to="/portfolio" className="text-sm font-medium text-primary-600 hover:text-primary-700">
              Portfolio →
            </Link>
          }
        >
          {!totalsKnown ? (
            <LoadState query={performances.find((q) => q.isError) ?? portfoliosQuery} />
          ) : holdings.length === 0 ? (
            <p className="text-gray-500 text-sm">No holdings yet. Add one on the Portfolio page.</p>
          ) : (
            <ul className="divide-y divide-gray-100">
              {holdings.map((h) => (
                <li key={h.id} className="py-2 flex items-center justify-between gap-3">
                  <Link to={`/stock/${h.symbol}`} className="font-medium text-primary-600 hover:text-primary-700">{h.symbol}</Link>
                  <span className="text-sm text-gray-900 ml-auto">
                    {h.current_value != null ? `${money(h.current_value)} ${h.currency ?? ''}` : 'No price'}
                  </span>
                  <span className={`text-sm w-20 text-right ${(h.gain_loss_percent ?? 0) >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                    {h.gain_loss_percent != null ? `${h.gain_loss_percent >= 0 ? '+' : ''}${h.gain_loss_percent.toFixed(2)}%` : ''}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <TrendingCard />

        {problems.length > 0 && (
          <Card title="System Status">
            <div className="space-y-4">
              {problems.map(([key, name, status]) => (
                <div key={key} className="flex items-center justify-between">
                  <span className="text-sm text-gray-600">{name}</span>
                  <span className="px-2 py-1 rounded-full text-xs font-medium bg-red-100 text-red-800">{status}</span>
                </div>
              ))}
            </div>
          </Card>
        )}

        {/* Recent Alerts */}
        <Card
          title="Recent Alerts"
          action={
            <Link to="/alerts" className="text-sm font-medium text-primary-600 hover:text-primary-700">
              View all →
            </Link>
          }
        >
          {!alertsData ? (
            <LoadState query={alertsQuery} />
          ) : alerts.length === 0 ? (
            <p className="text-gray-500 text-sm">No alerts configured yet</p>
          ) : (
            <div className="space-y-3">
              {recentAlerts.map((alert: any) => (
                <div key={alert.id} className="flex items-center justify-between py-2 border-b border-gray-100 last:border-0">
                  <div>
                    <p className="font-medium text-gray-900">{alert.symbol}</p>
                    <p className="text-sm text-gray-500">{alert.condition}</p>
                  </div>
                  <span className={`px-2 py-1 rounded-full text-xs font-medium ${
                    alert.status === 'active' ? 'bg-blue-100 text-blue-800' :
                    alert.status === 'triggered' ? 'bg-orange-100 text-orange-800' :
                    'bg-gray-100 text-gray-800'
                  }`}>
                    {alert.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}
