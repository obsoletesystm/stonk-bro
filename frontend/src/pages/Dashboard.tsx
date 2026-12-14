import { useQuery, useQueries } from '@tanstack/react-query'
import { TrendingUp, TrendingDown, DollarSign, Bell, Newspaper } from 'lucide-react'
import Card from '../components/Card'
import StatCard from '../components/StatCard'
import Term from '../components/Term'
import Loader from '../components/Loader'
import LoadState from '../components/LoadState'
import { getHealth, getPortfolios, getPortfolioPerformance, getAlerts, getNews } from '../lib/api'
import type { Portfolio, PortfolioPerformance } from '../types'
import { Link } from 'react-router-dom'
import { money, pricesUpdated } from '../lib/format'

export default function Dashboard() {
  const { data: healthData, isLoading: healthLoading } = useQuery({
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

  const newsQuery = useQuery({
    queryKey: ['news'],
    queryFn: async () => {
      const res = await getNews({ page_size: 5 })
      return res.data
    },
  })

  if (healthLoading) return <Loader />

  const alertsData = alertsQuery.data
  const newsData = newsQuery.data
  const alerts = alertsData || []
  // A figure that has not arrived shows "-", never zero
  const totalsKnown = !!portfoliosData && performances.every((q) => q.data)
  const failed = [portfoliosQuery, alertsQuery, newsQuery, ...performances].filter((q) => q.isError && !q.data)

  const perf = performances.flatMap((q) => (q.data ? [q.data] : []))
  const totalValue = perf.reduce((sum, p) => sum + p.total_value, 0)
  const totalCost = perf.reduce((sum, p) => sum + p.total_cost, 0)
  const totalGain = perf.reduce((sum, p) => sum + p.total_gain_loss, 0)
  const totalGainPercent = totalCost > 0 ? (totalGain / totalCost) * 100 : 0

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

        <StatCard label="Active Alerts" term="alert" value={alertsData ? activeAlerts : '-'} icon={Bell}>
            {triggeredAlerts > 0 && (
                <p className="text-sm text-orange-600 mt-1">{triggeredAlerts} triggered</p>
              )}
          </StatCard>

        <StatCard label="News Articles" value={newsData?.total ?? '-'} icon={Newspaper}>
            <p className="text-sm text-gray-500 mt-1">saved in total</p>
          </StatCard>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* System Status */}
        <Card title="System Status">
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <span className="text-sm text-gray-600">Database</span>
              <span className={`px-2 py-1 rounded-full text-xs font-medium ${
                healthData?.database === 'healthy' ? 'bg-green-100 text-green-800' : 'bg-red-100 text-red-800'
              }`}>
                {healthData?.database || 'Unknown'}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-sm text-gray-600">Redis Cache</span>
              <span className={`px-2 py-1 rounded-full text-xs font-medium ${
                healthData?.redis === 'healthy' ? 'bg-green-100 text-green-800' : 'bg-red-100 text-red-800'
              }`}>
                {healthData?.redis || 'Unknown'}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-sm text-gray-600">Celery Worker</span>
              <span className={`px-2 py-1 rounded-full text-xs font-medium ${
                healthData?.celery === 'healthy' ? 'bg-green-100 text-green-800' : 'bg-yellow-100 text-yellow-800'
              }`}>
                {healthData?.celery || 'Unknown'}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-sm text-gray-600">Ollama</span>
              <span className={`px-2 py-1 rounded-full text-xs font-medium ${
                healthData?.ollama === 'healthy' ? 'bg-green-100 text-green-800' : 'bg-red-100 text-red-800'
              }`}>
                {healthData?.ollama || 'Unknown'}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-sm text-gray-600">News Processing</span>
              <span className={`px-2 py-1 rounded-full text-xs font-medium ${
                healthData?.processing === 'healthy' ? 'bg-green-100 text-green-800' : 'bg-red-100 text-red-800'
              }`}>
                {healthData?.processing || 'Unknown'}
              </span>
            </div>
          </div>
        </Card>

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
