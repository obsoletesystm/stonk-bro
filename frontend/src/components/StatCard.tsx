import type { ComponentType, ReactNode } from 'react'
import Card from './Card'
import Term from './Term'
import type { TermKey } from '../lib/glossary'

interface StatCardProps {
  label: string
  term?: TermKey // explains the label
  value: ReactNode
  icon: ComponentType<{ className?: string }>
  valueClassName?: string
  iconClassName?: string
  children?: ReactNode // extra lines under the value
}

// One number with a label and an icon: the card used across the dashboard, portfolio, alerts and news pages
export default function StatCard({
  label,
  term,
  value,
  icon: Icon,
  valueClassName = 'text-2xl font-bold text-gray-900 mt-1',
  iconClassName = 'w-8 h-8 text-primary-600',
  children,
}: StatCardProps) {
  return (
    <Card>
      <div className="flex items-center justify-between">
        <div>
          <p className="text-sm font-medium text-gray-600">
            {label}
            {term && <Term name={term} />}
          </p>
          <p className={valueClassName}>{value}</p>
          {children}
        </div>
        <Icon className={iconClassName} />
      </div>
    </Card>
  )
}
