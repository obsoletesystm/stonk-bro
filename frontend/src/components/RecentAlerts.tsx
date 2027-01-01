import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { format } from 'date-fns'
import Card from './Card'
import { markNotificationsRead } from '../lib/api'
import { price } from '../lib/format'
import { useNotifications } from '../lib/useNotifications'
import type { Notification, Notifications } from '../types'

function sentence({ symbol, condition, threshold, price: at }: Notification) {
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
  const newest = data?.notifications[0]?.id
  const unread = data?.unread_count ?? 0

  // Being here is seeing them. Only the count is cleared, so the new rows stay marked until the next fetch.
  useEffect(() => {
    if (!unread || newest === undefined) return
    markNotificationsRead(newest).then(() =>
      queryClient.setQueryData<Notifications>(['notifications'], (old) => old && { ...old, unread_count: 0 })
    )
  }, [unread, newest, queryClient])

  if (!data?.notifications.length) return null

  return (
    <div className="mb-8">
      <Card title="Recent">
        <ul className="divide-y divide-gray-100 max-h-72 overflow-y-auto">
          {data.notifications.map((n) => (
            <li key={n.id}>
              <Link to={`/stock/${n.symbol}`} className="flex items-start justify-between gap-3 py-3 hover:bg-gray-50">
                <span className={n.read_at ? 'text-gray-700' : 'font-semibold text-gray-900'}>
                  {!n.read_at && <span className="inline-block w-2 h-2 mr-2 rounded-full bg-primary-600" aria-label="New" />}
                  {sentence(n)}
                </span>
                <span className="text-sm text-gray-500 whitespace-nowrap">
                  {format(new Date(n.triggered_at), 'MMM d, h:mm a')}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}
