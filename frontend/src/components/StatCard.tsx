
import {
  Ticket,
  Clock3,
  ShieldAlert,
  CheckCircle2,
  Sparkles,
} from 'lucide-react'

import type { LucideIcon } from 'lucide-react'

interface StatCardProps {
  label: string
  value: string
  animatedValue?: string
  loading?: boolean
  helper: string
  icon: string | LucideIcon
  tone: 'blue' | 'green' | 'red' | 'purple' | 'orange'
}

const toneIcons = {
  blue: Ticket,
  orange: Clock3,
  red: ShieldAlert,
  green: CheckCircle2,
  purple: Sparkles,
}

export default function StatCard({
  label,
  value,
  animatedValue,
  loading = false,
  helper,
  tone,
  icon,
}: StatCardProps) {
  const Icon = typeof icon === 'string' ? toneIcons[tone] : icon

  return (
    <article className={`stat-card stat-card--${tone}`}>
      <div className="stat-value-row">
        <p className="stat-label">{label}</p>

        <span
          className={`stat-icon ${tone}`}
          aria-hidden="true"
        >
          <Icon size={25} strokeWidth={2.2} />
        </span>
      </div>

      <strong className={`stat-value${animatedValue !== undefined ? ' stat-value--counting' : ''}${loading ? ' stat-value--loading' : ''}`}>
        <span aria-hidden={animatedValue !== undefined ? true : undefined}>{animatedValue ?? value}</span>
        {animatedValue !== undefined && <>
          <span className="sr-only">{value}</span>
          <span className="stat-value-reserve" aria-hidden="true" data-value={value} />
        </>}
      </strong>
      <p className="stat-helper">{helper}</p>
    </article>
  )
}
