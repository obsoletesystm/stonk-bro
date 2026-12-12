import Loader from './Loader'

// Shown while a page has no data yet. An empty state ("No alerts yet") must only follow an answer:
// shown for a slow or failed request, it looks like the data is gone.
export default function LoadState({ query }: { query: { isError: boolean; refetch: () => unknown } }) {
  if (!query.isError) return <Loader />
  return (
    <div className="p-8 text-center">
      <p className="text-red-600 mb-3">Could not load. Your saved data is not affected.</p>
      <button
        onClick={() => query.refetch()}
        className="px-4 py-2 border border-gray-300 text-gray-700 rounded-lg font-medium hover:bg-gray-50"
      >
        Try again
      </button>
    </div>
  )
}
