import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import Card from './Card'
import { createAlert, dismissRecommendation, errorDetail, getRecommendations } from '../lib/api'
import { price } from '../lib/format'
import type { Recommendation } from '../types'

const SHOWN = 5

function inWords({ symbol, condition, threshold }: Recommendation) {
  const text: Record<string, string> = {
    PRICE_ABOVE: `goes above ${price(threshold, symbol)}`,
    PRICE_BELOW: `drops below ${price(threshold, symbol)}`,
    PRICE_CHANGE_PERCENT: `moves ${threshold}% or more in a day`,
    VOLUME_ABOVE: `trades more than ${threshold.toLocaleString()} shares`,
    SENTIMENT_BELOW: 'gets clearly negative news',
    NEWS_VOLUME_SPIKE: `gets ${threshold} times its usual news`,
  }
  return `${symbol} ${text[condition] ?? condition}`
}

export default function SuggestedAlerts() {
  const queryClient = useQueryClient()
  const [all, setAll] = useState(false)
  // under ['alerts'], so whatever changes an alert also refreshes the suggestions
  const { data } = useQuery({
    queryKey: ['alerts', 'recommendations'],
    queryFn: async () => (await getRecommendations()).data as Recommendation[],
  })
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['alerts'] })
  const add = useMutation({
    mutationFn: ({ symbol, condition, threshold, reason }: Recommendation) =>
      createAlert({ symbol, condition, threshold_value: threshold, message: reason }),
    onSuccess: refresh,
  })
  const dismiss = useMutation({
    mutationFn: ({ symbol, condition }: Recommendation) => dismissRecommendation({ symbol, condition }),
    onSuccess: refresh,
  })

  if (!data?.length) return null
  const failed = add.error ?? dismiss.error
  const busy = add.isPending || dismiss.isPending

  return (
    <div className="mb-8">
      <Card title="Suggested" subtitle="Worth watching for stocks you hold. Not advice.">
        {failed && <p role="alert" className="text-sm text-red-600 mb-3">{errorDetail(failed, 'Could not save. Try again.')}</p>}
        <ul className="divide-y divide-gray-100">
          {(all ? data : data.slice(0, SHOWN)).map((r) => (
            <li key={`${r.symbol} ${r.condition}`} className="flex flex-wrap items-center justify-between gap-2 py-3">
              <div>
                <Link to={`/stock/${r.symbol}`} className="font-medium text-gray-900 hover:text-primary-600">
                  {inWords(r)}
                </Link>
                <p className="text-sm text-gray-500">{r.reason}</p>
              </div>
              <div className="flex gap-2">
                <button
                  onClick={() => add.mutate(r)}
                  disabled={busy}
                  aria-label={`Add alert: ${inWords(r)}`}
                  className="px-4 py-2 rounded-lg text-sm font-medium bg-primary-600 text-white hover:bg-primary-700 disabled:opacity-50"
                >
                  Add
                </button>
                <button
                  onClick={() => dismiss.mutate(r)}
                  disabled={busy}
                  aria-label={`Dismiss: ${inWords(r)}`}
                  className="px-4 py-2 rounded-lg text-sm font-medium bg-gray-100 text-gray-700 hover:bg-gray-200 disabled:opacity-50"
                >
                  Dismiss
                </button>
              </div>
            </li>
          ))}
        </ul>
        {data.length > SHOWN && (
          <button onClick={() => setAll((v) => !v)} className="mt-3 text-sm text-primary-600 hover:underline">
            {all ? 'Show fewer' : `Show all ${data.length}`}
          </button>
        )}
      </Card>
    </div>
  )
}
