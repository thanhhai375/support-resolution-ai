import { CircleAlert, Inbox, LoaderCircle } from 'lucide-react'
import type { ReactNode } from 'react'

interface WorkspaceStateProps {
  status?: 'empty' | 'loading' | 'error'
  title: string
  description?: string
  children?: ReactNode
  compact?: boolean
}

const stateIcons = { empty: Inbox, loading: LoaderCircle, error: CircleAlert }

export default function WorkspaceState({ status = 'empty', title, description, children, compact = false }: WorkspaceStateProps) {
  const Icon = stateIcons[status]
  return (
    <div className={`workspace-state workspace-state--${status}${compact ? ' workspace-state--compact' : ''}`}>
      <div role={status === 'error' ? 'alert' : 'status'} className="workspace-state-copy">
        <span className="workspace-state-icon"><Icon size={20} aria-hidden="true" /></span>
        <strong>{title}</strong>
        {description && <p>{description}</p>}
      </div>
      {children}
    </div>
  )
}
