import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link2 } from 'lucide-react'
import Card from '../components/Card'
import Loader from '../components/Loader'
import { getAliases, approveAlias, rejectAlias, errorDetail } from '../lib/api'
import type { AliasStatus } from '../lib/api'
import type { CompanyAlias } from '../types'

const STATUSES: AliasStatus[] = ['pending', 'approved', 'rejected']

export default function Aliases() {
  const queryClient = useQueryClient()
  const [status, setStatus] = useState<AliasStatus>('pending')
  const [showOnce, setShowOnce] = useState(false)

  const { data, isLoading, isError } = useQuery({
    queryKey: ['aliases', status],
    queryFn: async (): Promise<CompanyAlias[]> => (await getAliases(status)).data,
  })

  const review = useMutation({
    mutationFn: ({ id, approve, symbol }: { id: number; approve: boolean; symbol: string }) =>
      approve ? approveAlias(id, symbol) : rejectAlias(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['aliases'] }),
  })

  // The model guesses a lot of one-off names. Most-seen come first, so hiding the singles
  // never hides a name that has come up twice. Past 500 rows the hidden count is a floor.
  const all = data ?? []
  const hideOnce = status === 'pending' && !showOnce
  const aliases = hideOnce ? all.filter((a) => a.seen_count > 1) : all
  const hidden = all.length - aliases.length

  return (
    <div className="p-4 md:p-8">
      <div className="mb-8">
        <Link to="/settings" className="text-sm text-primary-600 hover:text-primary-700">← Settings</Link>
        <h1 className="text-3xl font-bold text-gray-900 mt-2">Company Aliases</h1>
        <p className="text-gray-600 mt-2">
          Names found in news that the model thinks belong to a ticker. Approve the right ones, fix the
          symbol if it is wrong, reject the rest. Only approved names link news to a stock, and only for
          news processed after you approve. A new name that Yahoo's search confirms is approved by itself;
          reject it under Approved if it is wrong.
        </p>
      </div>

      <div className="mb-6 flex items-center space-x-2">
        {STATUSES.map((s) => (
          <button
            key={s}
            onClick={() => setStatus(s)}
            className={`px-4 py-2 rounded-lg text-sm font-medium transition-colors ${
              status === s ? 'bg-primary-600 text-white' : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
            }`}
          >
            {s.charAt(0).toUpperCase() + s.slice(1)}
          </button>
        ))}
      </div>

      {hideOnce && hidden > 0 && (
        <p className="mb-4 text-sm text-gray-600">
          {hidden}
          {all.length >= 500 ? '+' : ''} names seen only once are hidden.{' '}
          <button onClick={() => setShowOnce(true)} className="text-primary-600 hover:text-primary-700 font-medium">
            Show them
          </button>
        </p>
      )}
      {status === 'pending' && showOnce && (
        <p className="mb-4 text-sm text-gray-600">
          Showing names seen only once.{' '}
          <button onClick={() => setShowOnce(false)} className="text-primary-600 hover:text-primary-700 font-medium">
            Hide them
          </button>
        </p>
      )}

      {review.isError && (
        <div className="mb-4 bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg text-sm">
          {errorDetail(review.error, 'Could not save. The symbol must look like AAPL or SHOP.TO.')}
        </div>
      )}

      <Card>
        {isLoading ? (
          <Loader />
        ) : isError ? (
          <p className="text-red-600">Could not load the aliases. Try reloading.</p>
        ) : aliases.length === 0 ? (
          <div className="text-center py-12">
            <Link2 className="w-16 h-16 text-gray-400 mx-auto mb-4" />
            <h3 className="text-lg font-semibold text-gray-900 mb-2">No {status} aliases</h3>
            <p className="text-gray-600">
              {status === 'pending' ? 'Nothing is waiting for review.' : `No aliases have been ${status} yet.`}
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm md:text-base">
              <thead>
                <tr className="border-b border-gray-200">
                  <th className="text-left py-3 px-2 md:px-4 font-semibold text-gray-700">Name in the news</th>
                  <th className="text-left py-3 px-2 md:px-4 font-semibold text-gray-700">Symbol</th>
                  <th className="hidden md:table-cell text-right py-3 px-4 font-semibold text-gray-700">Seen</th>
                  <th className="text-right py-3 px-2 md:px-4 font-semibold text-gray-700">Actions</th>
                </tr>
              </thead>
              <tbody>
                {aliases.map((alias) => (
                  <AliasRow
                    key={alias.id}
                    alias={alias}
                    busy={review.isPending && review.variables?.id === alias.id}
                    onReview={(approve, symbol) => review.mutate({ id: alias.id, approve, symbol })}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  )
}

interface AliasRowProps {
  alias: CompanyAlias
  busy: boolean
  onReview: (approve: boolean, symbol: string) => void
}

function AliasRow({ alias, busy, onReview }: AliasRowProps) {
  const [symbol, setSymbol] = useState(alias.symbol)
  const cleaned = symbol.trim().toUpperCase()
  const placeholder = ['NONE', 'NULL', 'NA'].includes(cleaned) // as in company_linker.py; the API refuses these

  return (
    <tr className="border-b border-gray-100 hover:bg-gray-50 transition-colors">
      <td className="py-3 px-2 md:px-4 font-medium text-gray-900">{alias.alias}</td>
      <td className="py-3 px-2 md:px-4">
        <input
          value={symbol}
          onChange={(e) => setSymbol(e.target.value)}
          aria-label={`Symbol for ${alias.alias}`}
          maxLength={12}
          title={placeholder ? 'Not a ticker: type the right symbol or reject' : undefined}
          className="w-24 md:w-28 px-3 py-1.5 border border-gray-300 rounded-lg uppercase focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
        />
      </td>
      <td className="hidden md:table-cell py-3 px-4 text-right text-gray-600">{alias.seen_count}</td>
      <td className="py-3 px-2 md:px-4">
        <div className="flex flex-col md:flex-row items-end md:items-center justify-end gap-2">
          {alias.status !== 'approved' && (
            <button
              onClick={() => onReview(true, cleaned)}
              disabled={busy || !cleaned || placeholder}
              className="px-4 py-1.5 bg-primary-600 text-white rounded-lg text-sm font-medium hover:bg-primary-700 transition-colors disabled:opacity-50"
            >
              Approve
            </button>
          )}
          {alias.status !== 'rejected' && (
            <button
              onClick={() => onReview(false, cleaned)}
              disabled={busy}
              className="px-4 py-1.5 border border-gray-300 text-gray-700 rounded-lg text-sm font-medium hover:bg-gray-50 transition-colors disabled:opacity-50"
            >
              Reject
            </button>
          )}
        </div>
      </td>
    </tr>
  )
}
