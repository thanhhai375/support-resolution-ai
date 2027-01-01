import { useTranslate } from '../preferences/settings'
import { ticketPriorityLabels, ticketStatusLabels, type TicketPriority, type ReadTicketStatus } from '../types/ticket'

const statusTone: Record<ReadTicketStatus, string> = {
  OPEN: 'processing',
  AI_SOLVED: 'pending',
  PENDING_REVIEW: 'pending',
  PROCESSING: 'processing',
  HAZARD_ESCALATED: 'escalated',
  ESCALATED: 'escalated',
  RESOLVED: 'resolved',
  CLOSED: 'closed',
}

export function TicketStatusBadge({ status }: { status: ReadTicketStatus }) {
  const t = useTranslate()
  return <span className="ticket-badge ticket-status-badge" data-tone={statusTone[status]}>{t(ticketStatusLabels[status])}</span>
}

export function TicketPriorityBadge({ priority }: { priority: TicketPriority }) {
  const t = useTranslate()
  return <span className="ticket-badge" data-tone={priority.toLowerCase()}>{t(ticketPriorityLabels[priority])}</span>
}
