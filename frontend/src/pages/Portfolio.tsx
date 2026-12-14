import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Plus, Upload, Pencil, Trash2, TrendingUp, TrendingDown, DollarSign, Percent, BarChart3 } from 'lucide-react'
import Card from '../components/Card'
import StatCard from '../components/StatCard'
import Term from '../components/Term'
import Loader from '../components/Loader'
import LoadState from '../components/LoadState'
import AddHoldingModal from '../components/AddHoldingModal'
import ImportActivityModal from '../components/ImportActivityModal'
import EditHoldingModal from '../components/EditHoldingModal'
import { getPortfolios, getPortfolioPerformance, createPortfolio, deleteHolding, errorDetail } from '../lib/api'
import { usePreferences } from '../lib/preferences'
import type { Portfolio, Holding, PortfolioPerformance } from '../types'
import { money, pricesUpdated } from '../lib/format'
import { Link } from 'react-router-dom'

function CreatePortfolioForm() {
  const queryClient = useQueryClient()
  const [name, setName] = useState('TFSA')
  const create = useMutation({
    mutationFn: () => createPortfolio({ name: name.trim() }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['portfolios'] }),
  })

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        create.mutate()
      }}
      className="flex items-center justify-center space-x-3"
    >
      <input
        value={name}
        onChange={(e) => setName(e.target.value)}
        required
        maxLength={100}
        aria-label="Portfolio name"
        className="px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
      />
      <button
        type="submit"
        disabled={create.isPending || !name.trim()}
        className="px-6 py-3 bg-primary-600 text-white rounded-lg font-medium hover:bg-primary-700 transition-colors inline-flex items-center space-x-2 disabled:opacity-50"
      >
        <Plus className="w-5 h-5" />
        <span>{create.isPending ? 'Creating...' : 'Create Portfolio'}</span>
      </button>
      {create.isError && (
        <span className="text-sm text-red-600">
          {errorDetail(create.error, 'Could not create the portfolio')}
        </span>
      )}
    </form>
  )
}

export default function Portfolio() {
  const [selectedPortfolio, setSelectedPortfolio] = useState<number | null>(null)
  const [isAddHoldingModalOpen, setIsAddHoldingModalOpen] = useState(false)
  const [isImportOpen, setIsImportOpen] = useState(false)
  const [editing, setEditing] = useState<Holding | null>(null)
  const [{ defaultPortfolioId: defaultId }] = usePreferences()
  const queryClient = useQueryClient()
  const remove = useMutation({
    mutationFn: (id: number) => deleteHolding(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['portfolio-performance'] }),
  })

  const portfoliosQuery = useQuery({
    queryKey: ['portfolios'],
    queryFn: async () => {
      const res = await getPortfolios()
      return res.data
    },
  })
  const portfoliosData = portfoliosQuery.data

  const portfolios: Portfolio[] = portfoliosData || []
  const portfolio = selectedPortfolio
    ? portfolios.find((p) => p.id === selectedPortfolio)
    : portfolios.find((p) => p.id === defaultId) ?? portfolios[0]

  // One server call gives the holdings and the totals: it values a holding with no price at
  // cost, so a Yahoo gap does not show up as a loss. The Dashboard reads the same query.
  const { data: perf, isError: perfFailed } = useQuery({
    queryKey: ['portfolio-performance', portfolio?.id],
    queryFn: async (): Promise<PortfolioPerformance> => (await getPortfolioPerformance(portfolio!.id)).data,
    enabled: !!portfolio?.id,
    refetchInterval: 60_000, // keeps prices current; pauses while the tab is hidden
  })

  const holdings: Holding[] = perf?.holdings ?? []

  if (!portfoliosData) return <LoadState query={portfoliosQuery} />

  if (portfolios.length === 0) {
    return (
      <div className="p-4 md:p-8">
        <div className="text-center py-12">
          <BarChart3 className="w-16 h-16 text-gray-400 mx-auto mb-4" />
          <h3 className="text-lg font-semibold text-gray-900 mb-2">No portfolios yet</h3>
          <p className="text-gray-600 mb-6">Create your first portfolio to start tracking your investments</p>
          <CreatePortfolioForm />
        </div>
      </div>
    )
  }

  const totalValue = perf?.total_value ?? 0
  const totalCost = perf?.total_cost ?? 0
  const totalGain = perf?.total_gain_loss ?? 0
  const totalGainPercent = perf?.total_gain_loss_percent ?? 0

  const gainers = holdings.filter((h) => (h.gain_loss || 0) > 0).length
  const losers = holdings.filter((h) => (h.gain_loss || 0) < 0).length

  return (
    <div className="p-4 md:p-8">
      {/* Header */}
      <div className="flex items-center justify-between mb-8">
        <div>
          <h1 className="text-3xl font-bold text-gray-900">Portfolio</h1>
          <p className="text-gray-600 mt-2">Track your holdings and performance</p>
          {perf?.prices_as_of && <p className="text-sm text-gray-500 mt-1">{pricesUpdated(perf.prices_as_of)}</p>}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {portfolio && (
            <button
              onClick={() => setIsImportOpen(true)}
              className="px-6 py-3 bg-white border border-gray-300 text-gray-700 rounded-lg font-medium hover:bg-gray-50 transition-colors inline-flex items-center space-x-2"
            >
              <Upload className="w-5 h-5" />
              <span>Import</span>
            </button>
          )}
          <button
            onClick={() => setIsAddHoldingModalOpen(true)}
            className="px-6 py-3 bg-primary-600 text-white rounded-lg font-medium hover:bg-primary-700 transition-colors inline-flex items-center space-x-2"
          >
            <Plus className="w-5 h-5" />
            <span>Add Holding</span>
          </button>
        </div>
      </div>

      {/* Portfolio Selector */}
      {portfolios.length > 1 && (
        <div className="mb-6">
          <select
            aria-label="Portfolio"
            value={portfolio?.id || ''}
            onChange={(e) => setSelectedPortfolio(Number(e.target.value))}
            className="px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
          >
            {portfolios.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </div>
      )}

      {!perf ? (
        perfFailed ? (
          <p className="text-red-600">Could not load this portfolio's values. Try reloading.</p>
        ) : (
          <Loader />
        )
      ) : (
        <>
        {/* Overview Cards */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-8">
          <StatCard label={`Total Value (${perf?.currency ?? 'CAD'})`} value={money(totalValue)} icon={DollarSign} term="totalValue" />

          <Card>
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-medium text-gray-600">
                  Total Gain/Loss
                  <Term name="gainLoss" />
                </p>
                <p className={`text-2xl font-bold mt-1 ${totalGain >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                  {totalGain >= 0 ? '+' : ''}{money(totalGain)}
                </p>
                <p className={`text-sm mt-1 ${totalGain >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                  {totalGain >= 0 ? '+' : ''}{totalGainPercent.toFixed(2)}%
                </p>
              </div>
              {totalGain >= 0 ? (
                <TrendingUp className="w-8 h-8 text-green-600" />
              ) : (
                <TrendingDown className="w-8 h-8 text-red-600" />
              )}
            </div>
          </Card>

          <StatCard label="Total Cost" term="totalCost" value={money(totalCost)} icon={DollarSign} iconClassName="w-8 h-8 text-gray-600" />

          <StatCard label="Holdings" value={holdings.length} icon={Percent}>
            <p className="text-sm text-gray-500 mt-1">
                  <span className="text-green-600">{gainers}↑</span> /{' '}
                  <span className="text-red-600">{losers}↓</span>
                </p>
          </StatCard>
        </div>

        {perf?.usd_cad_rate != null && (
          <p className="text-sm text-gray-500 -mt-4 mb-8">
            USD holdings are converted at 1 USD = {perf.usd_cad_rate.toFixed(4)} {perf.currency}. A gain or loss from the exchange rate is not shown.
          </p>
        )}
        {perf && perf.unconverted_symbols.length > 0 && (
          <p className="text-sm text-red-600 -mt-4 mb-8">
            Not in the totals, because the USD to {perf.currency} rate could not be loaded: {perf.unconverted_symbols.join(', ')}. Reload to try again.
          </p>
        )}

        {/* Holdings Table */}
        <Card title="Holdings" subtitle="Current portfolio positions">
          {holdings.length === 0 ? (
            <div className="text-center py-12">
              <p className="text-gray-500">No holdings in this portfolio</p>
              <button
                onClick={() => setIsAddHoldingModalOpen(true)}
                className="mt-4 px-6 py-2 bg-primary-600 text-white rounded-lg font-medium hover:bg-primary-700 transition-colors"
              >
                Add Your First Holding
              </button>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm md:text-base">
                <thead>
                  <tr className="border-b border-gray-200">
                    <th className="text-left py-3 px-1 md:px-4 font-semibold text-gray-700">Symbol</th>
                    <th className="hidden md:table-cell text-right py-3 px-1 md:px-4 font-semibold text-gray-700">Shares</th>
                    <th className="hidden md:table-cell text-right py-3 px-1 md:px-4 font-semibold text-gray-700 whitespace-nowrap">
                      Avg Cost
                      <Term name="averageCost" />
                    </th>
                    <th className="hidden md:table-cell text-right py-3 px-1 md:px-4 font-semibold text-gray-700">Current Price</th>
                    <th className="text-right py-3 px-1 md:px-4 font-semibold text-gray-700">Market Value</th>
                    <th className="hidden md:table-cell text-right py-3 px-1 md:px-4 font-semibold text-gray-700">Total Cost</th>
                    <th className="text-right py-3 px-1 md:px-4 font-semibold text-gray-700 whitespace-nowrap">
                      Gain/Loss
                      <Term name="gainLoss" />
                    </th>
                    <th className="hidden md:table-cell text-right py-3 px-1 md:px-4 font-semibold text-gray-700">Return %</th>
                    <th className="py-3 px-1 md:px-4"></th>
                  </tr>
                </thead>
                <tbody>
                  {holdings.map((holding) => (
                    <tr
                      key={holding.id}
                      className="border-b border-gray-100 hover:bg-gray-50 transition-colors"
                    >
                      <td className="py-4 px-1 md:px-4">
                        <Link to={`/stock/${holding.symbol}`} className="font-semibold text-primary-600 hover:text-primary-700">
                          {holding.symbol}
                        </Link>
                        {holding.currency && (
                          <span className="ml-2 text-xs text-gray-500">{holding.currency}</span>
                        )}
                      </td>
                      <td className="hidden md:table-cell py-4 px-1 md:px-4 text-right text-gray-900">
                        {holding.shares.toLocaleString()}
                      </td>
                      <td className="hidden md:table-cell py-4 px-1 md:px-4 text-right text-gray-900">
                        ${holding.average_cost.toFixed(2)}
                      </td>
                      <td className="hidden md:table-cell py-4 px-1 md:px-4 text-right text-gray-900">
                        {holding.current_price != null ? `$${holding.current_price.toFixed(2)}` : '-'}
                      </td>
                      <td className="py-4 px-1 md:px-4 text-right font-medium text-gray-900">
                        {holding.current_value != null
                          ? money(holding.current_value)
                          : '-'}
                      </td>
                      <td className="hidden md:table-cell py-4 px-1 md:px-4 text-right text-gray-600">
                        {holding.total_cost != null ? money(holding.total_cost) : '-'}
                      </td>
                      <td
                        className={`py-4 px-1 md:px-4 text-right font-medium ${
                          holding.gain_loss == null
                            ? 'text-gray-500'
                            : holding.gain_loss >= 0
                            ? 'text-green-600'
                            : 'text-red-600'
                        }`}
                      >
                        {holding.gain_loss == null
                          ? '-'
                          : `${holding.gain_loss >= 0 ? '+' : ''}${money(holding.gain_loss)}`}
                      </td>
                      <td
                        className={`hidden md:table-cell py-4 px-1 md:px-4 text-right font-semibold ${
                          holding.gain_loss_percent == null
                            ? 'text-gray-500'
                            : holding.gain_loss_percent >= 0
                            ? 'text-green-600'
                            : 'text-red-600'
                        }`}
                      >
                        {holding.gain_loss_percent == null
                          ? '-'
                          : `${holding.gain_loss_percent >= 0 ? '+' : ''}${holding.gain_loss_percent.toFixed(2)}%`}
                      </td>
                      <td className="py-4 px-1 md:px-4">
                        <div className="flex flex-col md:flex-row items-end md:items-center justify-end md:space-x-1">
                          <button
                            onClick={() => setEditing(holding)}
                            className="p-2 text-gray-600 hover:text-primary-600 hover:bg-primary-50 rounded-lg transition-colors"
                            title={`Edit ${holding.symbol}`}
                          >
                            <Pencil className="w-4 h-4" />
                          </button>
                          <button
                            onClick={() => {
                              if (window.confirm(`Remove ${holding.symbol} from this portfolio? Its transactions are kept.`)) {
                                remove.mutate(holding.id)
                              }
                            }}
                            disabled={remove.isPending}
                            className="p-2 text-gray-600 hover:text-red-600 hover:bg-red-50 rounded-lg transition-colors disabled:opacity-50"
                            title={`Remove ${holding.symbol}`}
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr className="border-t-2 border-gray-300 font-semibold">
                    <td className="py-4 px-1 md:px-4 text-gray-900">TOTAL ({perf?.currency ?? 'CAD'})</td>
                    <td className="hidden md:table-cell py-4 px-1 md:px-4"></td>
                    <td className="hidden md:table-cell py-4 px-1 md:px-4"></td>
                    <td className="hidden md:table-cell py-4 px-1 md:px-4"></td>
                    <td className="py-4 px-1 md:px-4 text-right text-gray-900">
                      {money(totalValue)}
                    </td>
                    <td className="hidden md:table-cell py-4 px-1 md:px-4 text-right text-gray-900">
                      {money(totalCost)}
                    </td>
                    <td
                      className={`py-4 px-1 md:px-4 text-right ${
                        totalGain >= 0 ? 'text-green-600' : 'text-red-600'
                      }`}
                    >
                      {totalGain >= 0 ? '+' : ''}{money(totalGain)}
                    </td>
                    <td
                      className={`hidden md:table-cell py-4 px-1 md:px-4 text-right ${
                        totalGainPercent >= 0 ? 'text-green-600' : 'text-red-600'
                      }`}
                    >
                      {totalGainPercent >= 0 ? '+' : ''}{totalGainPercent.toFixed(2)}%
                    </td>
                    <td className="px-1 md:px-4"></td>
                  </tr>
                </tfoot>
              </table>
            </div>
          )}
        </Card>

        </>
      )}

      {/* Add Holding Modal */}
      <EditHoldingModal holding={editing} onClose={() => setEditing(null)} />

      {portfolio && (
        <ImportActivityModal isOpen={isImportOpen} onClose={() => setIsImportOpen(false)} portfolioId={portfolio.id} />
      )}

      {portfolio && (
        <AddHoldingModal
          isOpen={isAddHoldingModalOpen}
          onClose={() => setIsAddHoldingModalOpen(false)}
          portfolioId={portfolio.id}
        />
      )}
    </div>
  )
}
