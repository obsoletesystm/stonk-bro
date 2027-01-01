import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Bell, Calculator, Newspaper, SlidersHorizontal, Trash2, Link2 } from 'lucide-react'
import Card from '../components/Card'
import Loader from '../components/Loader'
import LoadState from '../components/LoadState'
import StatCard from '../components/StatCard'
import {
  getTFSARoom,
  updatePortfolio,
  getPortfolios,
  getCashMovements,
  addCashMovement,
  deleteCashMovement,
  sendTestNotification,
  errorDetail,
} from '../lib/api'
import { usePreferences } from '../lib/preferences'
import type { Portfolio } from '../types'
import { money } from '../lib/format'
import CollectionSettings from '../components/CollectionSettings'

const input = 'px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500'
const button =
  'px-5 py-2 bg-primary-600 text-white rounded-lg font-medium hover:bg-primary-700 transition-colors disabled:opacity-50'

interface CashMovement {
  id: number
  kind: 'deposit' | 'withdrawal'
  amount: number
  occurred_on: string
  notes?: string | null
}

function TFSASettings() {
  const queryClient = useQueryClient()
  const [form, setForm] = useState({ kind: 'deposit', amount: '', occurred_on: new Date().toLocaleDateString('en-CA') }) // local date: toISOString is UTC

  const portfoliosQuery = useQuery({
    queryKey: ['portfolios'],
    queryFn: async () => (await getPortfolios()).data as Portfolio[],
  })
  const portfolios = portfoliosQuery.data
  const tfsa = portfolios?.find((p) => p.is_tfsa) // birth year, earlier contributions and deposits are saved on this portfolio

  // Typing is kept here and saved with the button, so each keystroke is not a request
  const [details, setDetails] = useState<{ birthYear: string; prior: string } | null>(null)
  useEffect(() => {
    if (tfsa && details === null) {
      // Values typed here before they were saved on the server are offered once: press Save to keep them
      let old: { birthYear?: number; otherContributions?: number } = {}
      try {
        old = JSON.parse(localStorage.getItem('stonk-bro-preferences') || '{}')
      } catch {
        // an unreadable old value is just ignored
      }
      setDetails({
        birthYear: String(tfsa.birth_year ?? old.birthYear ?? ''),
        prior: String(tfsa.prior_contributions || old.otherContributions || 0),
      })
    }
  }, [tfsa, details])

  const saveDetails = useMutation({
    mutationFn: () =>
      updatePortfolio(tfsa!.id, {
        birth_year: details!.birthYear ? parseInt(details!.birthYear, 10) : null,
        prior_contributions: parseFloat(details!.prior) || 0,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['portfolios'] })
      queryClient.invalidateQueries({ queryKey: ['tfsa-room'] })
    },
  })

  const room = useQuery({
    queryKey: ['tfsa-room', tfsa?.birth_year, tfsa?.prior_contributions],
    queryFn: async () => (await getTFSARoom()).data,
    enabled: !!tfsa?.birth_year,
  })

  const movements = useQuery({
    queryKey: ['cash-movements', tfsa?.id],
    queryFn: async () => (await getCashMovements(tfsa!.id)).data as CashMovement[],
    enabled: !!tfsa,
  })

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ['cash-movements'] })
    queryClient.invalidateQueries({ queryKey: ['tfsa-room'] })
  }
  const add = useMutation({
    mutationFn: () => addCashMovement(tfsa!.id, { ...form, amount: parseFloat(form.amount) }),
    onSuccess: () => {
      setForm({ ...form, amount: '' })
      refresh()
    },
  })
  const remove = useMutation({ mutationFn: (id: number) => deleteCashMovement(id), onSuccess: refresh })

  if (!portfolios) return <LoadState query={portfoliosQuery} />

  const r = room.data
  return (
    <div className="space-y-6">
      <Card title="Your details">
        {!tfsa || !details ? (
          <p className="text-gray-600">Create a TFSA portfolio on the Portfolio page first.</p>
        ) : (
          <form
            onSubmit={(e) => {
              e.preventDefault()
              saveDetails.mutate()
            }}
          >
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label htmlFor="birth-year" className="block text-sm font-medium text-gray-700 mb-1">Birth year</label>
                <input
                  id="birth-year"
                  type="number"
                  min="1900"
                  max={new Date().getFullYear()}
                  value={details.birthYear}
                  onChange={(e) => setDetails({ ...details, birthYear: e.target.value })}
                  className={`${input} w-full`}
                />
                <p className="text-xs text-gray-500 mt-1">Room starts the year you turn 18 (2009 at the earliest).</p>
              </div>
              <div>
                <label htmlFor="other-contrib" className="block text-sm font-medium text-gray-700 mb-1">
                  Contributions made before the deposits listed below
                </label>
                <input
                  id="other-contrib"
                  type="number"
                  min="0"
                  step="0.01"
                  value={details.prior}
                  onChange={(e) => setDetails({ ...details, prior: e.target.value })}
                  className={`${input} w-full`}
                />
                <p className="text-xs text-gray-500 mt-1">Enter this once. Take it from your CRA My Account.</p>
              </div>
            </div>
            <div className="mt-4 flex items-center space-x-3">
              <button type="submit" disabled={saveDetails.isPending} className={button}>
                {saveDetails.isPending ? 'Saving...' : 'Save'}
              </button>
              {saveDetails.isSuccess && <span className="text-green-700 text-sm">Saved</span>}
              {saveDetails.error && <span className="text-red-600 text-sm">{errorDetail(saveDetails.error, 'Could not save.')}</span>}
            </div>
          </form>
        )}
      </Card>

      {!tfsa?.birth_year ? (
        <p className="text-gray-600">Enter your birth year to see your contribution room.</p>
      ) : room.isError ? (
        <p className="text-red-600">{errorDetail(room.error, 'Could not work out your room.')}</p>
      ) : !r ? (
        <Loader />
      ) : (
        <>
          {r.limits_out_of_date && (
            <div className="bg-yellow-50 border border-yellow-200 text-yellow-800 px-4 py-3 rounded-lg text-sm">
              The CRA limit table stops at {r.limits_through}. This year's limit is not counted, so your real room is higher.
            </div>
          )}
          {r.over_contributed_by > 0 && (
            <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-lg text-sm">
              Contributions are {money(r.over_contributed_by)} over the limit. The CRA charges 1% a month on the excess.
            </div>
          )}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            <StatCard label="Contribution room" term="tfsaRoom" value={money(r.contribution_room)} icon={Calculator} />
            <StatCard label="Total limit" value={money(r.total_limit)} icon={Calculator}>
              <p className="text-sm text-gray-500 mt-1">{r.years_eligible} years from {r.first_eligible_year}</p>
            </StatCard>
            <StatCard label="Deposits saved here" value={money(r.contributions)} icon={Calculator}>
              {r.withdrawals_pending > 0 && (
                <p className="text-sm text-gray-500 mt-1">
                  {money(r.withdrawals_pending)} withdrawn this year comes back on January 1
                </p>
              )}
            </StatCard>
          </div>
        </>
      )}

      <Card title="Deposits and withdrawals">
        {!tfsa ? (
          <p className="text-gray-600">Create a TFSA portfolio on the Portfolio page first.</p>
        ) : (
          <>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                add.mutate()
              }}
              className="flex flex-wrap items-end gap-3 mb-4"
            >
              <select aria-label="Type" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })} className={input}>
                <option value="deposit">Deposit</option>
                <option value="withdrawal">Withdrawal</option>
              </select>
              <input aria-label="Amount" type="number" min="0.01" step="0.01" required placeholder="Amount" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} className={input} />
              <input aria-label="Date" type="date" required value={form.occurred_on} onChange={(e) => setForm({ ...form, occurred_on: e.target.value })} className={input} />
              <button type="submit" disabled={add.isPending} className={button}>Add</button>
            </form>
            {add.error && <p className="text-red-600 text-sm mb-3">{errorDetail(add.error, 'Could not save.')}</p>}
            <p className="text-xs text-gray-500 mb-3">
              Importing a Wealthsimple export on the Portfolio page adds its e-transfers here as deposits. One you entered by hand with the same date and amount is not added again.
            </p>
            {!movements.data ? (
              <LoadState query={movements} />
            ) : movements.data.length === 0 ? (
              <p className="text-gray-500">Nothing saved yet.</p>
            ) : (
              <table className="w-full">
                <tbody>
                  {movements.data.map((m) => (
                    <tr key={m.id} className="border-b border-gray-100">
                      <td className="py-2 px-2 text-gray-700">{m.occurred_on}</td>
                      <td className="py-2 px-2 capitalize text-gray-700">{m.kind}</td>
                      <td className={`py-2 px-2 text-right font-medium ${m.kind === 'deposit' ? 'text-gray-900' : 'text-orange-600'}`}>{money(m.amount)}</td>
                      <td className="py-2 px-2 text-right">
                        <button
                          onClick={() => window.confirm(`Delete this ${m.kind} of ${money(m.amount)}?`) && remove.mutate(m.id)}
                          className="p-2 text-gray-600 hover:text-red-600 hover:bg-red-50 rounded-lg"
                          title="Delete"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </>
        )}
      </Card>
    </div>
  )
}

function NotificationSettings() {
  const test = useMutation({ mutationFn: sendTestNotification })
  return (
    <Card title="Alert notifications">
      <p className="text-gray-700 mb-4">
        Triggered alerts are sent to a Discord channel. The webhook address is a secret, so it is set on the server
        as <code className="bg-gray-100 px-1 rounded">DISCORD_WEBHOOK_URL</code>, not here. Send a test message to check it works.
      </p>
      <button onClick={() => test.mutate()} disabled={test.isPending} className={button}>
        {test.isPending ? 'Sending...' : 'Send test message'}
      </button>
      {test.isSuccess && <p className="text-green-700 text-sm mt-3">Sent. Check your Discord channel.</p>}
      {test.error && <p className="text-red-600 text-sm mt-3">{errorDetail(test.error, 'Could not send.')}</p>}
    </Card>
  )
}

function PreferenceSettings() {
  const [prefs, update] = usePreferences()
  const { data: portfolios } = useQuery({
    queryKey: ['portfolios'],
    queryFn: async () => (await getPortfolios()).data as Portfolio[],
  })
  return (
    <Card title="Portfolio page">
      <label htmlFor="default-portfolio" className="block text-sm font-medium text-gray-700 mb-1">Open this portfolio first</label>
      <select
        id="default-portfolio"
        value={prefs.defaultPortfolioId ?? ''}
        onChange={(e) => update({ defaultPortfolioId: e.target.value ? Number(e.target.value) : null })}
        className={input}
      >
        <option value="">The first one</option>
        {portfolios?.map((p) => (
          <option key={p.id} value={p.id}>{p.name}</option>
        ))}
      </select>
      <p className="text-xs text-gray-500 mt-2">Saved in this browser only.</p>
    </Card>
  )
}

export default function Settings() {
  const [activeTab, setActiveTab] = useState<'tfsa' | 'collection' | 'notifications' | 'preferences'>('tfsa')
  const tabs = [
    { id: 'tfsa' as const, label: 'TFSA Room', icon: Calculator },
    { id: 'collection' as const, label: 'News Collection', icon: Newspaper },
    { id: 'notifications' as const, label: 'Notifications', icon: Bell },
    { id: 'preferences' as const, label: 'Preferences', icon: SlidersHorizontal },
  ]

  return (
    <div className="p-8">
      <div className="mb-8">
        <h1 className="text-3xl font-bold text-gray-900">Settings</h1>
        <p className="text-gray-600 mt-2">Only settings that change something are listed here</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-4 gap-8">
        <div className="lg:col-span-1 space-y-2">
          {tabs.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              onClick={() => setActiveTab(id)}
              className={`w-full flex items-center space-x-3 px-4 py-3 rounded-lg transition-colors text-left ${
                activeTab === id ? 'bg-primary-600 text-white' : 'bg-white text-gray-700 hover:bg-gray-50 border border-gray-200'
              }`}
            >
              <Icon className="w-5 h-5" />
              <span className="font-medium">{label}</span>
            </button>
          ))}
          <Link
            to="/aliases"
            className="w-full flex items-center space-x-3 px-4 py-3 rounded-lg bg-white text-gray-700 hover:bg-gray-50 border border-gray-200"
          >
            <Link2 className="w-5 h-5" />
            <span className="font-medium">Company Aliases</span>
          </Link>
        </div>
        <div className="lg:col-span-3">
          {activeTab === 'tfsa' && <TFSASettings />}
          {activeTab === 'collection' && <CollectionSettings />}
          {activeTab === 'notifications' && <NotificationSettings />}
          {activeTab === 'preferences' && <PreferenceSettings />}
        </div>
      </div>
    </div>
  )
}
