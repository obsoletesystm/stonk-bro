import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { format } from 'date-fns'
import Card from './Card'
import { markNotificationsRead, muteNewsNotices, unmuteNewsNotices } from '../lib/api'
import { price } from '../lib/format'
import { useNotifications } from '../lib/useNotifications'
import type { AlertNotification, Notifications } from '../types'

function sentence({ symbol, condition, threshold, price: at }: AlertNotification) {
  const now = at === null ? '' : `, at ${price(at, symbol)}`
  const text: Record<string, string> = {
    PRICE_ABOVE: `went above ${price(threshold, symbol)}${now}`,
    PRICE_BELOW: `went below ${price(threshold, symbol)}${now}`,
    PRICE_CHANGE_PERCENT: `moved ${threshold}% or more in a day${now}`,
    VOLUME_ABOVE: `traded more than ${threshold.toLocaleString()} shares${now}`,
    SENTIMENT_ABOVE: 'has news that turned more positive',
    SENTIMENT_BELOW: 'has news that turned more negative',
    SENTIMENT_CHANGE: 'has a change in news tone',
    NEWS_VOLUME_SPIKE: 'is getting much more news than usual',
  }
  return `${symbol} ${text[condition] ?? 'triggered an alert'}`
}

export default function RecentAlerts() {
  const queryClient = useQueryClient()
  const { data } = useNotifications()
  const newest = (kind: 'alert' | 'news') => Math.max(0, ...(data?.notifications.filter((n) => n.kind === kind).map((n) => n.id) ?? []))
  const alertId = newest('alert')
  const newsId = newest('news')
  const unread = data?.unread_count ?? 0

  // Being here is seeing them. Only the count is cleared, so the new rows stay marked until the next fetch.
  useEffect(() => {
    if (!unread) return
    markNotificationsRead({ up_to: alertId, news_up_to: newsId }).then(() =>
      queryClient.setQueryData<Notifications>(['notifications'], (old) => old && { ...old, unread_count: 0 })
    )
  }, [unread, alertId, newsId, queryClient])

  const mute = useMutation({
    mutationFn: ({ symbol, muted }: { symbol: string; muted: boolean }) =>
      muted ? unmuteNewsNotices(symbol) : muteNewsNotices(symbol),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['notifications'] }),
  })

  if (!data?.notifications.length) return null

  return (
    <div className="mb-8">
      <Card title="Recent">
        <ul className="divide-y divide-gray-100 max-h-80 overflow-y-auto">
          {data.notifications.map((n) => (
            <li key={`${n.kind}-${n.id}`} className="flex items-start gap-3">
              <Link to={`/stock/${n.symbol}`} className="flex-1 min-w-0 flex flex-col sm:flex-row sm:items-start sm:justify-between gap-1 sm:gap-3 py-3 hover:bg-gray-50">
                <div>
                  <span className={n.read_at ? 'text-gray-700' : 'font-semibold text-gray-900'}>
                    {!n.read_at && <span className="inline-block w-2 h-2 mr-2 rounded-full bg-primary-600" aria-label="New" />}
                    {n.kind === 'news' ? n.message : sentence(n)}
                  </span>
                  {n.kind === 'news' && n.digest && <p className="text-sm text-gray-500 mt-1">{n.digest}</p>}
                </div>
                <span className="text-sm text-gray-500 whitespace-nowrap">
                  {format(new Date(n.triggered_at), 'MMM d, h:mm a')}
                </span>
              </Link>
              {n.kind === 'news' && (
                <button
                  onClick={() => mute.mutate({ symbol: n.symbol, muted: n.muted })}
                  disabled={mute.isPending}
                  aria-label={`${n.muted ? 'Unmute' : 'Mute'} news notices for ${n.symbol}`}
                  className="mt-3 text-sm text-primary-600 hover:underline disabled:opacity-50"
                >
                  {n.muted ? 'Unmute' : 'Mute'}
                </button>
              )}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}
