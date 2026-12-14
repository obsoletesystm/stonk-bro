import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import Modal from './Modal'
import { importWealthsimple, errorDetail } from '../lib/api'
import { money, price } from '../lib/format'

interface Props {
  isOpen: boolean
  onClose: () => void
  portfolioId: number
}

interface ImportResult {
  dry_run: boolean
  to_import: { date: string; symbol: string; type: string; shares: number; price: number }[]
  already_imported: number
  skipped: Record<string, number>
  imported: number
  deposits_to_import: { date: string; amount: number }[]
  imported_deposits: number
  restored_symbols: string[]
  not_restored_symbols: string[]
  untracked_symbols: string[]
  deposits_already_entered_by_hand: number
  failed: string[]
}

export default function ImportActivityModal({ isOpen, onClose, portfolioId }: Props) {
  const queryClient = useQueryClient()
  const [csv, setCsv] = useState('')
  const [result, setResult] = useState<ImportResult | null>(null)

  const run = useMutation({
    mutationFn: async ({ text, dryRun }: { text: string; dryRun: boolean }) =>
      (await importWealthsimple(portfolioId, text, dryRun)).data as ImportResult,
    onSuccess: (data) => {
      setResult(data)
      if (!data.dry_run) {
        for (const key of ['portfolio-performance', 'cash-movements', 'tfsa-room']) queryClient.invalidateQueries({ queryKey: [key] })
      }
    },
  })

  const close = () => {
    setCsv('')
    setResult(null)
    run.reset()
    onClose()
  }

  const choose = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    const text = await file.text()
    setCsv(text)
    setResult(null)
    run.mutate({ text, dryRun: true }) // preview first: nothing is saved yet
  }

  const done = result && !result.dry_run
  const skipped = result ? Object.entries(result.skipped) : []
  const trades = result?.to_import.length ?? 0
  const deposits = result?.deposits_to_import.length ?? 0
  const toImport = [trades && `${trades} trade${trades === 1 ? '' : 's'}`, deposits && `${deposits} deposit${deposits === 1 ? '' : 's'}`]
    .filter(Boolean)
    .join(' and ')

  return (
    <Modal isOpen={isOpen} onClose={close} title="Import Wealthsimple activity" size="lg">
      <div className="space-y-4">
        <p className="text-sm text-gray-600">
          Choose an activity export (CSV) for one account. Buys and sells are added to this portfolio.
          Rows you already imported are skipped, so importing a newer export is safe.
        </p>

        <input
          type="file"
          accept=".csv,text/csv"
          aria-label="Activity export file"
          onChange={choose}
          className="block w-full text-sm text-gray-700 file:mr-4 file:px-4 file:py-2 file:rounded-lg file:border-0 file:bg-primary-50 file:text-primary-700 file:font-medium"
        />

        {run.isPending && <p className="text-sm text-gray-600">Reading the file...</p>}

        {run.error && (
          <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg text-sm">
            {errorDetail(run.error, 'Could not read that file.')}
          </div>
        )}

        {result && (
          <div className="space-y-3 text-sm">
            {done ? (
              <p className="font-medium text-green-700">
                Imported {result.imported} transaction{result.imported === 1 ? '' : 's'}.
              </p>
            ) : (
              <p className="font-medium text-gray-900">
                {result.to_import.length === 0
                  ? deposits > 0 ? 'No new trades.' : 'Nothing new to import.'
                  : `${result.to_import.length} new transaction${result.to_import.length === 1 ? '' : 's'} to import:`}
              </p>
            )}

            {!done && result.to_import.length > 0 && (
              <div className="max-h-56 overflow-y-auto border border-gray-200 rounded-lg">
                <table className="w-full">
                  <tbody>
                    {result.to_import.map((t, i) => (
                      <tr key={i} className="border-b border-gray-100 last:border-0">
                        <td className="py-2 px-3 text-gray-600">{t.date}</td>
                        <td className="py-2 px-3 capitalize">{t.type}</td>
                        <td className="py-2 px-3 font-medium">{t.symbol}</td>
                        <td className="py-2 px-3 text-right">{t.shares}</td>
                        <td className="py-2 px-3 text-right">@ {price(t.price, t.symbol)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {result.deposits_to_import.length > 0 && (
              <p className="text-gray-700">
                {result.dry_run ? 'Deposits to add' : 'Deposits added'}:{' '}
                {result.deposits_to_import.length} totalling{' '}
                {money(result.deposits_to_import.reduce((sum, d) => sum + d.amount, 0))}
                . They count toward your TFSA contributions.
              </p>
            )}
            {result.restored_symbols.length > 0 && (
              <p className="text-gray-700">
                {result.dry_run ? 'Holdings to bring back' : 'Holdings brought back'}: {result.restored_symbols.join(', ')}.
              </p>
            )}
            {result.untracked_symbols.length > 0 && (
              <p className="text-amber-700">
                {result.untracked_symbols.join(', ')}: some shares you hold are not in the trade history (added or edited by hand). Buys in this file are added on top. If they are the same shares, remove the holding before importing.
              </p>
            )}
            {result.not_restored_symbols.length > 0 && (
              <p className="text-amber-700">
                Removed holdings this file cannot fully rebuild: {result.not_restored_symbols.join(', ')}. Check their share count, or import an export with their full history.
              </p>
            )}
            {result.deposits_already_entered_by_hand > 0 && (
              <p className="text-gray-600">
                {result.deposits_already_entered_by_hand} deposits match ones you entered by hand (same date and amount), so they were not added again.
              </p>
            )}
            {result.already_imported > 0 && (
              <p className="text-gray-600">{result.already_imported} already imported, skipped.</p>
            )}
            {skipped.length > 0 && (
              <p className="text-gray-600">
                Not imported: {skipped.map(([why, n]) => `${n} × ${why}`).join(', ')}.
              </p>
            )}
            {result.failed.length > 0 && (
              <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg">
                <p className="font-medium">{result.failed.length} could not be added:</p>
                <ul className="list-disc ml-5">
                  {result.failed.map((f) => (
                    <li key={f}>{f}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}

        <div className="flex items-center justify-end space-x-3 pt-4 border-t border-gray-200">
          <button
            type="button"
            onClick={close}
            className="px-6 py-2 border border-gray-300 text-gray-700 rounded-lg font-medium hover:bg-gray-50 transition-colors"
          >
            {done ? 'Close' : 'Cancel'}
          </button>
          {result && !done && toImport && (
            <button
              type="button"
              disabled={run.isPending}
              onClick={() => run.mutate({ text: csv, dryRun: false })}
              className="px-6 py-2 bg-primary-600 text-white rounded-lg font-medium hover:bg-primary-700 transition-colors disabled:opacity-50"
            >
              Import {toImport}
            </button>
          )}
        </div>
      </div>
    </Modal>
  )
}
