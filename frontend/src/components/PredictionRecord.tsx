import { useQuery } from '@tanstack/react-query'
import { getPredictionScorecard } from '../lib/api'
import type { PredictionScorecard } from '../types'

const pct = (n: number, digits = 0) => `${(n * 100).toFixed(digits)}%`

// How this stock's logged predictions turned out. Shown even when the prediction itself is hidden.
export default function PredictionRecord({ symbol }: { symbol: string }) {
  const { data } = useQuery({
    queryKey: ['prediction-scorecard', symbol],
    queryFn: async () => (await getPredictionScorecard(symbol)).data as PredictionScorecard,
  })
  if (!data) return null
  return (
    <p className="mt-4 pt-4 border-t border-gray-200 text-xs text-gray-600">
      {data.measured === 0
        ? `Track record: no prediction measured yet (${data.logged} logged).`
        : `Track record over ${data.measured} day${data.measured === 1 ? '' : 's'}: direction right ${pct(data.direction_right ?? 0)} (always guessing up: ${pct(data.always_up_right ?? 0)}). Typical miss ${pct(data.rmse ?? 0, 2)}, against ${pct(data.no_change_rmse ?? 0, 2)} for guessing no change.`}
    </p>
  )
}
