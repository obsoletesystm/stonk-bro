import { Fragment } from 'react'
import { useQuery } from '@tanstack/react-query'
import Card from './Card'
import LoadState from './LoadState'
import { getWatchScorecard } from '../lib/api'
import type { WatchScorecard as Scorecard, WatchScorecardTotals } from '../types'

const pct = (n: number, digits = 0) => `${n >= 0 ? '+' : ''}${(n * 100).toFixed(digits)}%`

function Row({ label, group, totals, first }: { label?: string; group: string; totals: WatchScorecardTotals; first?: boolean }) {
  return (
    <tr className={`border-gray-100 align-top ${first ? 'border-t' : ''}`}>
      <td className="px-4 py-2 font-medium">{label}</td>
      <td className="px-4 py-2 text-gray-600">{group}</td>
      {totals.settled === 0 ? (
        <td colSpan={5} className="px-4 py-2 text-gray-400">Nothing measured yet</td>
      ) : (
        <>
          <td className="px-4 py-2">{totals.settled}</td>
          <td className="px-4 py-2">{totals.up} ({Math.round((totals.share_up ?? 0) * 100)}%)</td>
          <td className={`px-4 py-2 ${(totals.average ?? 0) >= 0 ? 'text-green-700' : 'text-red-700'}`}>{pct(totals.average ?? 0, 1)}</td>
          <td className="px-4 py-2">{totals.no_quote}</td>
          <td className="px-4 py-2 text-gray-600">
            {totals.worst.map((w) => `${w.symbol} ${w.change === null ? 'no price' : pct(w.change)}`).join(', ')}
          </td>
        </>
      )}
    </tr>
  )
}

// How past lists did. It is here to show whether the list is any good, so a stock with no price at the
// check date is counted, as down 100%, and never left out.
export default function WatchScorecard() {
  const query = useQuery({
    queryKey: ['watch-scorecard'],
    queryFn: async () => (await getWatchScorecard()).data as Scorecard,
  })
  const data = query.data
  return (
    <Card
      title="Scorecard"
      subtitle="How the stocks on past lists moved afterwards. A stock with no price counts as down 100%."
      className="mt-6"
    >
      {!data ? (
        <LoadState query={query} />
      ) : data.picks === 0 ? (
        <p className="p-6 text-gray-500 text-sm">No list saved yet. Each weekday scan saves one.</p>
      ) : (
        <div className="overflow-x-auto">
          <p className="px-4 pt-3 text-sm text-gray-600">
            {data.picks} picks since {data.first_session}. A stock on the list on several days counts each day. Days are trading days after the list date. On the news means at least 2 headlines and twice the usual volume when listed; only the {data.with_news_data} latest picks have that data, so the split starts small.
          </p>
          <table className="w-full text-sm max-md:whitespace-nowrap">
            <thead>
              <tr className="text-left text-gray-500 border-b border-gray-200">
                <th className="px-4 py-2 font-medium">After</th>
                <th className="px-4 py-2 font-medium">Group</th>
                <th className="px-4 py-2 font-medium">Measured</th>
                <th className="px-4 py-2 font-medium">Up</th>
                <th className="px-4 py-2 font-medium">Average move</th>
                <th className="px-4 py-2 font-medium">No price</th>
                <th className="px-4 py-2 font-medium">Worst</th>
              </tr>
            </thead>
            <tbody>
              {data.horizons.map((h) => (
                <Fragment key={h.days}>
                  <Row label={`${h.days} ${h.days === 1 ? 'day' : 'days'}`} group="All" totals={h} first />
                  <Row group="On the news" totals={h.on_news} />
                  <Row group="Not on the news" totals={h.no_news} />
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}
