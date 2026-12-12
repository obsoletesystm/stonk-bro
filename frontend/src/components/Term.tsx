import { useState } from 'react'
import { createPortal } from 'react-dom'
import { HelpCircle } from 'lucide-react'
import Modal from './Modal'
import { glossary, type TermKey } from '../lib/glossary'

export function Explanation({ short, more }: { short: string; more: string[] }) {
  return (
    <div className="space-y-3 text-gray-700">
      <p className="font-medium">{short}</p>
      {more.map((p) => (
        <p key={p}>{p}</p>
      ))}
    </div>
  )
}

// A "?" beside a word: hover for the short explanation, click for the full one
export default function Term({ name }: { name: TermKey }) {
  const [open, setOpen] = useState(false)
  const { title, short, more } = glossary[name]
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        title={short}
        aria-label={`What is ${title}?`}
        className="inline-flex align-middle ml-1 text-gray-400 hover:text-primary-600"
      >
        <HelpCircle className="w-4 h-4" />
      </button>
      {/* Mounted only when open, and outside the label so it does not inherit the label's text style */}
      {open &&
        createPortal(
          <Modal isOpen onClose={() => setOpen(false)} title={title}>
            <Explanation short={short} more={more} />
          </Modal>,
          document.body,
        )}
    </>
  )
}
