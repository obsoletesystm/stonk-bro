import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { format } from 'date-fns'
import Card from './Card'
import Loader from './Loader'
import { errorDetail, getCollectionRuns, getNewsSources, startCollection, switchNewsSource } from '../lib/api'

interface Run {
  id: number
  ran_at: string
  status: 'success' | 'skipped' | 'failed'
  new_items: number
  feeds: { name: string; new: number; error: string | null }[]
  error: string | null
}

interface Sources {
  feeds: { id: number; name: string | null; identifier: string; is_active: boolean }[]
  newsapi_key_set: boolean
}

function NewsSources() {
  const queryClient = useQueryClient()
  const sources = useQuery({
    queryKey: ['news-sources'],
    queryFn: async () => (await getNewsSources()).data as Sources,
  })
  const toggle = useMutation({
    mutationFn: ({ id, on }: { id: number; on: boolean }) => switchNewsSource(id, on),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ['news-sources'] }),
  })

  return (
    <Card title="News sources">
      {sources.isError ? (
        <p className="text-red-600">{errorDetail(sources.error, 'Could not load the sources.')}</p>
      ) : !sources.data ? (
        <Loader />
      ) : (
        <>
          <p className="text-gray-700 mb-3">A Yahoo feed for each stock you hold is read too, without a switch.</p>
          <ul className="divide-y divide-gray-100">
            {sources.data.feeds.map((f) => (
              <li key={f.id} className="py-2">
                <label className="flex items-start gap-3 cursor-pointer">
                  <input
                    type="checkbox"
                    className="mt-1 h-4 w-4"
                    checked={f.is_active}
                    disabled={toggle.isPending}
                    onChange={(e) => toggle.mutate({ id: f.id, on: e.target.checked })}
                  />
                  <span className="min-w-0">
                    <span className="block text-gray-900">{f.name ?? f.identifier}</span>
                    <span className="block text-xs text-gray-500 break-all">{f.identifier}</span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
          {toggle.error && <p className="text-red-600 text-sm mt-3">{errorDetail(toggle.error, 'Could not change that feed.')}</p>}
          <p className="text-gray-700 mt-4">
            NewsAPI (searches for stocks you hold or have alerts on): {sources.data.newsapi_key_set ? 'key set' : 'no key set'}. The key is set on the server
            as <code className="bg-gray-100 px-1 rounded">NEWS_API_KEY</code>.
          </p>
        </>
      )}
    </Card>
  )
}

export default function CollectionSettings() {
  // The newest run id when "Run now" was pressed. A newer one means that run has finished
  const [waitingFrom, setWaitingFrom] = useState<number | null>(null)
  const runs = useQuery({
    queryKey: ['collection-runs'],
    queryFn: async () => (await getCollectionRuns()).data as Run[],
    refetchInterval: (query) => (waitingFrom !== null && (query.state.data?.[0]?.id ?? 0) <= waitingFrom ? 3000 : 30000),
  })
  const newest = runs.data?.[0]?.id ?? 0
  const waiting = waitingFrom !== null && newest <= waitingFrom
  const start = useMutation({ mutationFn: startCollection, onSuccess: () => setWaitingFrom(newest) })

  return (
    <div className="space-y-6">
    <NewsSources />
    <Card title="News collection">
      <p className="text-gray-700 mb-4">News feeds are read every hour. New items reach the News page after the next scoring run, within about 30 minutes.</p>
      <button
        onClick={() => start.mutate()}
        disabled={start.isPending || waiting || !runs.data}
        className="px-5 py-2 bg-primary-600 text-white rounded-lg font-medium hover:bg-primary-700 transition-colors disabled:opacity-50"
      >
        {start.isPending || waiting ? 'Running...' : 'Run now'}
      </button>
      {start.error && <p className="text-red-600 text-sm mt-3">{errorDetail(start.error, 'Could not start the collection.')}</p>}

      {runs.isError ? (
        <p className="text-red-600 mt-4">{errorDetail(runs.error, 'Could not load the history.')}</p>
      ) : !runs.data ? (
        <Loader />
      ) : runs.data.length === 0 ? (
        <p className="text-gray-600 mt-4">No runs recorded yet.</p>
      ) : (
        <ul className="mt-4 divide-y divide-gray-100">
          {runs.data.map((run) => {
            const broken = run.feeds.filter((f) => f.error).length
            return (
              <li key={run.id} className="py-3">
                <details>
                  <summary className="cursor-pointer text-gray-900">
                    {format(new Date(run.ran_at), 'MMM d, h:mm a')} · {run.new_items} new
                    {run.status !== 'success' && <span className="text-red-600"> · {run.status}</span>}
                    {broken > 0 && <span className="text-amber-700"> · {broken} feed{broken === 1 ? '' : 's'} with a problem</span>}
                  </summary>
                  {run.error && <p className="text-sm text-red-600 mt-2">{run.error}</p>}
                  <ul className="text-sm text-gray-600 mt-2 space-y-1">
                    {run.feeds.map((f) => (
                      <li key={f.name}>
                        {f.name}: {f.new} new{f.error && <span className="text-amber-700"> ({f.error})</span>}
                      </li>
                    ))}
                  </ul>
                </details>
              </li>
            )
          })}
        </ul>
      )}
    </Card>
    </div>
  )
}
