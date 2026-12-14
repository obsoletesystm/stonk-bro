import { useEffect } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { trainModel, getTrainingStatus, errorDetail } from '../lib/api'

// Shown for a holding with no model yet, so it does not have to wait for the weekly training
export default function TrainModel({ symbol }: { symbol: string }) {
  const queryClient = useQueryClient()
  const start = useMutation({ mutationFn: async () => (await trainModel(symbol)).data as { task_id: string } })
  const taskId = start.data?.task_id

  const status = useQuery({
    queryKey: ['training', taskId],
    queryFn: async () => (await getTrainingStatus(taskId!)).data as { status: string; error?: string },
    enabled: !!taskId,
    refetchInterval: (query) => (['success', 'failed'].includes(query.state.data?.status ?? '') ? false : 3000),
  })
  const state = status.data?.status

  useEffect(() => {
    if (state === 'success') queryClient.invalidateQueries({ queryKey: ['stock-prediction', symbol] })
  }, [state, symbol, queryClient])

  const busy = start.isPending || (!!taskId && state !== 'success' && state !== 'failed')
  const problem = start.error
    ? errorDetail(start.error, 'Could not start training.')
    : state === 'failed'
    ? status.data?.error
    : null

  return (
    <div className="py-6 space-y-3 text-sm text-gray-600">
      <p>No model has been trained for this stock yet.</p>
      <button
        onClick={() => start.mutate()}
        disabled={busy}
        className="px-4 py-2 bg-primary-600 text-white rounded-lg font-medium hover:bg-primary-700 transition-colors disabled:opacity-50"
      >
        {busy ? 'Training...' : 'Train model'}
      </button>
      {busy && <p>This takes a few minutes, longer if other jobs are waiting.</p>}
      {problem && <p className="text-red-600">{problem}</p>}
    </div>
  )
}
