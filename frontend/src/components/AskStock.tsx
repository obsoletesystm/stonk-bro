import { FormEvent, useEffect, useRef, useState } from 'react'
import { format } from 'date-fns'
import { Send } from 'lucide-react'
import Card from './Card'
import { API_BASE_URL } from '../lib/api'

interface Source {
  title: string
  url: string
  published_at: string
  source: string
}

// A message meant for the person, as opposed to a network or parse failure
class AskError extends Error {}

// One question at a time, answered from this stock's recent prices, your holding and its news of the
// last 30 days. The server streams JSON lines: the sources, then pieces of the answer, then {"done": true}.
export default function AskStock({ symbol }: { symbol: string }) {
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState('')
  const [sources, setSources] = useState<Source[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [asked, setAsked] = useState(false)
  const controller = useRef<AbortController | null>(null)

  useEffect(() => () => controller.current?.abort(), [])

  const ask = async (e: FormEvent) => {
    e.preventDefault()
    const text = question.trim()
    if (!text || busy) return
    const mine = new AbortController()
    controller.current = mine
    setBusy(true)
    setAsked(true)
    setAnswer('')
    setSources([])
    setError('')
    try {
      const res = await fetch(`${API_BASE_URL}/news/${encodeURIComponent(symbol)}/ask`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: text }),
        signal: mine.signal,
      })
      if (!res.ok) {
        const body = await res.json().catch(() => null)
        throw new AskError(typeof body?.detail === 'string' ? body.detail : 'Could not get an answer.')
      }
      const reader = res.body!.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      let finished = false
      for (;;) {
        const chunk = await reader.read()
        if (chunk.done) break
        buffer += decoder.decode(chunk.value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop() ?? ''
        for (const line of lines.filter(Boolean)) {
          const message = JSON.parse(line)
          if (message.sources) setSources(message.sources)
          if (message.text) setAnswer((a) => a + message.text)
          if (message.error) throw new AskError(message.error)
          if (message.done) finished = true
        }
      }
      if (!finished) throw new AskError('The answer was cut off. Try again.')
    } catch (err) {
      if (mine.signal.aborted) return
      setError(err instanceof AskError ? err.message : 'Could not get an answer.')
    } finally {
      if (!mine.signal.aborted) setBusy(false)
    }
  }

  return (
    <Card title="Ask about this stock" subtitle="Answers use its recent prices, your holding if you have one, and its headlines and short summaries from the last 30 days">
      <form onSubmit={ask} className="flex gap-3">
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          maxLength={500}
          aria-label={`Ask a question about ${symbol}`}
          placeholder="For example: why is it down this week?"
          className="flex-1 min-w-0 px-4 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
        />
        <button
          type="submit"
          disabled={busy || !question.trim()}
          className="px-4 py-2 bg-primary-600 text-white rounded-lg font-medium hover:bg-primary-700 disabled:opacity-50 inline-flex items-center space-x-2"
        >
          <Send className="w-4 h-4" />
          <span>Ask</span>
        </button>
      </form>

      <div aria-live="polite" className="mt-4">
        {busy && !answer && <p className="text-sm text-gray-500">Reading the prices and news. This can take half a minute.</p>}
        {answer && <p className="text-gray-900 whitespace-pre-wrap">{answer}</p>}
        {error && <p className="text-red-600">{error}</p>}
      </div>

      {sources.length > 0 && (
        <details className="mt-4 text-sm">
          <summary className="cursor-pointer text-gray-600 font-medium">Articles it read ({sources.length})</summary>
          <ul className="mt-2 space-y-1">
            {sources.map((s) => (
              <li key={s.url}>
                <a href={s.url} target="_blank" rel="noopener noreferrer" className="text-primary-600 hover:underline">
                  {s.title}
                </a>
                <span className="text-gray-500"> · {s.source} · {format(new Date(s.published_at), 'MMM d')}</span>
              </li>
            ))}
          </ul>
        </details>
      )}

      {asked && (
        <p className="mt-4 text-xs text-gray-500">
          A small local model wrote this and can be wrong. Check the figures and the articles. It is not investment advice.
        </p>
      )}
    </Card>
  )
}
