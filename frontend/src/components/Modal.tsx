import { ReactNode, useEffect, useRef } from 'react'
import { X } from 'lucide-react'

interface ModalProps {
  isOpen: boolean
  onClose: () => void
  title: string
  children: ReactNode
  size?: 'sm' | 'md' | 'lg' | 'xl'
}

export default function Modal({ isOpen, onClose, title, children, size = 'md' }: ModalProps) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const panelRef = useRef<HTMLDivElement>(null)

  // showModal() makes the page behind unreachable by keyboard and mouse
  useEffect(() => {
    if (!isOpen) return
    const opener = document.activeElement as HTMLElement | null
    dialogRef.current?.showModal()
    panelRef.current?.focus()
    return () => opener?.focus() // back to where the keyboard user was
  }, [isOpen])

  useEffect(() => {
    if (isOpen) {
      document.body.style.overflow = 'hidden'
    } else {
      document.body.style.overflow = 'unset'
    }
    return () => {
      document.body.style.overflow = 'unset'
    }
  }, [isOpen])

  if (!isOpen) return null

  const sizeClasses = {
    sm: 'max-w-md',
    md: 'max-w-lg',
    lg: 'max-w-2xl',
    xl: 'max-w-4xl',
  }

  return (
    // The dialog covers the screen, so a click beside the panel does not close it: a stray click
    // would throw away what was typed.
    <dialog
      ref={dialogRef}
      aria-label={title}
      // Escape. A cancelled file picker inside also fires "cancel", which must not close this.
      onCancel={(e) => {
        if (e.target !== e.currentTarget) return
        e.preventDefault()
        onClose()
      }}
      onClose={onClose} // the browser can close it anyway on a repeated Escape
      className="fixed inset-0 m-0 h-full w-full max-h-none max-w-none overflow-y-auto bg-transparent p-0 backdrop:bg-black/50"
    >
      <div className="flex min-h-full items-center justify-center p-4">
        <div
          ref={panelRef}
          tabIndex={-1}
          className={`relative bg-white rounded-lg shadow-xl w-full ${sizeClasses[size]} outline-none`}
        >
          {/* Header */}
          <div className="flex items-center justify-between px-6 py-4 border-b border-gray-200">
            <h3 className="text-lg font-semibold text-gray-900">{title}</h3>
            <button
              onClick={onClose}
              aria-label="Close"
              className="text-gray-400 hover:text-gray-600 transition-colors"
            >
              <X className="w-5 h-5" />
            </button>
          </div>

          {/* Content */}
          <div className="px-6 py-4">{children}</div>
        </div>
      </div>
    </dialog>
  )
}
