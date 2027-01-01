import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import Card from '../components/Card'
import LoadState from '../components/LoadState'
import WatchScorecard, { WatchScorecardSummary } from '../components/WatchScorecard'
import { getWatch } from '../lib/api'
import { usePreferences } from '../lib/preferences'
import type { WatchList, WatchStock } from '../types'

// A $0.015 stock must not read "$0.02"
const priceOf = (n: number) => `$${n.toFixed(n < 0.1 ? 4 : n < 1 ? 3 : 2)}`
const shares = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : `${Math.round(n / 1e3)}K`)
const cap = (n: number | null) => (n === null ? '-' : n >= 1e9 ? `$${(n / 1e9).toFixed(1)}B` : `$${(n / 1e6).toFixed(0)}M`)
const scannedAt = (iso: string) =>
  new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })

// Keeps what is being typed apart from the saved number: saving each keystroke made "0.5" read "0.55".
// Only a valid number is saved, and an empty field saves null: the scan's own limit, shown as the placeholder.
function NumberField({ label, value, placeholder, valid, step, onSave }: {
  label: string; value: number | null; placeholder?: number | null; valid: (n: number) => boolean; step: string
  onSave: (n: number | null) => void
}) {
  const [text, setText] = useState(value === null ? '' : String(value))
  return (
    <input
      aria-label={label}
      type="number" step={step} className="w-28 ml-1 px-2 py-1 border border-gray-300 rounded-md text-sm"
      placeholder={placeholder == null ? '' : String(placeholder)}
      value={text}
      onChange={(e) => {
        setText(e.target.value)
        if (e.target.value === '') onSave(null)
        else if (valid(Number(e.target.value))) onSave(Number(e.target.value))
      }}
      onBlur={() => setText(value === null ? '' : String(value))}
    />
  )
}

const change = (c: number | null) => (c === null ? '-' : `${c >= 0 ? '+' : ''}${(c * 100).toFixed(0)}%`)
const changeColour = (c: number | null) => (c === null ? 'text-gray-400' : c >= 0 ? 'text-green-700' : 'text-red-700')

function News({ stock: s }: { stock: WatchStock }) {
  return s.articles === 0 ? (
    <span className="text-gray-400">-</span>
  ) : (
    <>
      <p>{s.articles} {s.articles === 1 ? 'headline' : 'headlines'}</p>
      <div className="flex flex-wrap gap-1 my-1">
        {s.catalysts.map((c) => (
          <span key={c} className="px-2 py-0.5 rounded-full text-xs font-medium bg-blue-100 text-blue-800">{c}</span>
        ))}
      </div>
      {s.latest.map((a) => (
        <p key={a.title} className="text-xs">
          {a.url ? <a href={a.url} target="_blank" rel="noreferrer" className="text-primary-600 hover:text-primary-700">{a.title}</a> : a.title}
        </p>
      ))}
    </>
  )
}

function Flags({ flags }: { flags: string[] }) {
  return (
    <div className="flex flex-wrap gap-1">
      {flags.map((f) => (
        <span key={f} className="px-2 py-0.5 rounded-full text-xs font-medium bg-amber-100 text-amber-800">{f}</span>
      ))}
    </div>
  )
}

export default function Watch() {
  const [prefs, update] = usePreferences()
  const query = useQuery({
    queryKey: ['watch', prefs.watchMaxPrice, prefs.watchMinVolume],
    queryFn: async () => (await getWatch(prefs.watchMaxPrice, prefs.watchMinVolume)).data as WatchList,
  })
  const data = query.data

  return (
    <div className="p-4 md:p-8">
      <div className="mb-6">
        <h1 className="text-3xl font-bold text-gray-900">Watch</h1>
        <p className="text-gray-600 mt-2">Low-priced stocks trading far more than usual. Those with news about the company come first. A list to research, not a forecast.</p>
      </div>

      <div className="mb-6 p-4 bg-amber-50 border border-amber-200 rounded-lg text-sm text-amber-900">
        Most spikes in penny stocks fade. News about them is often written by the company, and a high volume says
        nothing about which way the price goes. Whether a stock can go in a TFSA depends on its exchange: confirm
        with the CRA before buying.
      </div>

      <WatchScorecardSummary />

      <Card
        title="Unusual volume"
        subtitle={data?.scanned_at ? `Scanned ${scannedAt(data.scanned_at)}, after the close on weekdays` : undefined}
        action={
          <div className="flex items-center gap-3 text-sm text-gray-600">
            <label>
              Price up to $
              <NumberField label="Highest price" value={prefs.watchMaxPrice} placeholder={data?.max_price} step="0.5" valid={(n) => n > 0} onSave={(n) => update({ watchMaxPrice: n })} />
            </label>
            <label>
              Volume at least
              <NumberField label="Lowest average volume" value={prefs.watchMinVolume} placeholder={data?.min_volume} step="50000" valid={(n) => n >= 0} onSave={(n) => update({ watchMinVolume: n })} />
            </label>
          </div>
        }
      >
        {!data ? (
          <LoadState query={query} />
        ) : data.stocks.length === 0 ? (
          <p className="p-6 text-gray-500 text-sm">
            {data.scanned_at
              ? 'No stock passes these limits. The scan only keeps what is under its own price cap, so the fields here can only narrow it.'
              : 'No scan yet. The first one runs after the market closes on a weekday.'}
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-gray-500 border-b border-gray-200">
                  <th className="px-2 md:px-4 py-2 font-medium">Stock</th>
                  <th className="px-2 md:px-4 py-2 font-medium">Price</th>
                  <th className="px-2 md:px-4 py-2 font-medium">Volume vs usual</th>
                  <th className="hidden md:table-cell px-4 py-2 font-medium">5 days</th>
                  <th className="hidden md:table-cell px-4 py-2 font-medium">Avg volume</th>
                  <th className="hidden md:table-cell px-4 py-2 font-medium">Market cap</th>
                  <th className="hidden md:table-cell px-4 py-2 font-medium">News, last 48 hours</th>
                  <th className="hidden md:table-cell px-4 py-2 font-medium">Flags</th>
                </tr>
              </thead>
              <tbody>
                {data.stocks.map((s) => (
                  <tr key={s.symbol} className="border-b border-gray-100 last:border-0 align-top">
                    <td className="px-2 md:px-4 py-3">
                      <Link to={`/stock/${s.symbol}`} className="font-medium text-primary-600 hover:text-primary-700">{s.symbol}</Link>
                      <p className="text-gray-500">{s.name}</p>
                      <p className="text-xs text-gray-400">{s.exchange}</p>
                      <div className="md:hidden mt-1 space-y-1">
                        <p className={changeColour(s.change_5d)}>5 days: {change(s.change_5d)}</p>
                        <Flags flags={s.flags} />
                        {s.articles > 0 && <News stock={s} />}
                      </div>
                    </td>
                    <td className="px-2 md:px-4 py-3 whitespace-nowrap">{priceOf(s.price)} {s.currency}</td>
                    <td className="px-2 md:px-4 py-3">{s.rel_volume.toFixed(1)}x</td>
                    <td className={`hidden md:table-cell px-4 py-3 ${changeColour(s.change_5d)}`}>{change(s.change_5d)}</td>
                    <td className="hidden md:table-cell px-4 py-3">{shares(s.avg_volume)}</td>
                    <td className="hidden md:table-cell px-4 py-3">{cap(s.market_cap)}</td>
                    <td className="hidden md:table-cell px-4 py-3 max-w-xs">
                      <News stock={s} />
                    </td>
                    <td className="hidden md:table-cell px-4 py-3">
                      <Flags flags={s.flags} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <WatchScorecard />
    </div>
  )
}
