import { useEffect, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import Modal from './Modal'
import { updateHolding, errorDetail } from '../lib/api'
import type { Holding } from '../types'

interface Props {
  holding: Holding | null // null = closed
  onClose: () => void
}

export default function EditHoldingModal({ holding, onClose }: Props) {
  const queryClient = useQueryClient()
  const [shares, setShares] = useState('')
  const [cost, setCost] = useState('')

  useEffect(() => {
    if (holding) {
      setShares(String(holding.shares))
      setCost(String(holding.average_cost))
    }
  }, [holding])

  const save = useMutation({
    mutationFn: () => updateHolding(holding!.id, { shares: parseFloat(shares), average_cost: parseFloat(cost) }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['portfolio-performance'] })
      onClose()
    },
  })

  const input =
    'w-full px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500'

  return (
    <Modal isOpen={!!holding} onClose={onClose} title={`Edit ${holding?.symbol ?? ''}`}>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          save.mutate()
        }}
        className="space-y-4"
      >
        <p className="text-sm text-gray-600">
          This corrects the holding itself. It does not add a transaction, so the history is unchanged.
        </p>
        <div>
          <label htmlFor="edit-shares" className="block text-sm font-medium text-gray-700 mb-1">
            Number of Shares
          </label>
          <input id="edit-shares" type="number" step="0.001" min="0" required value={shares} onChange={(e) => setShares(e.target.value)} className={input} />
        </div>
        <div>
          <label htmlFor="edit-cost" className="block text-sm font-medium text-gray-700 mb-1">
            Average Cost per Share
          </label>
          <input id="edit-cost" type="number" step="0.01" min="0" required value={cost} onChange={(e) => setCost(e.target.value)} className={input} />
        </div>
        {save.error && (
          <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg text-sm">
            {errorDetail(save.error, 'Could not save the holding.')}
          </div>
        )}
        <div className="flex items-center justify-end space-x-3 pt-4 border-t border-gray-200">
          <button type="button" onClick={onClose} className="px-6 py-2 border border-gray-300 text-gray-700 rounded-lg font-medium hover:bg-gray-50 transition-colors">
            Cancel
          </button>
          <button type="submit" disabled={save.isPending} className="px-6 py-2 bg-primary-600 text-white rounded-lg font-medium hover:bg-primary-700 transition-colors disabled:opacity-50">
            {save.isPending ? 'Saving...' : 'Save'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
