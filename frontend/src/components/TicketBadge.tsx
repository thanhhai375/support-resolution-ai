import { useTranslate } from '../preferences/settings'
import { ticketPriorityLabels, ticketStatusLabels, type TicketPriority, type TicketStatus } from '../types/ticket'

const statusTone: Record<TicketStatus, string> = {
  PENDING_REVIEW: 'pending',
  PROCESSING: 'processing',
  HAZARD_ESCALATED: 'escalated',
  ESCALATED: 'escalated',
  RESOLVED: 'resolved',
  AI_SOLVED: 'resolved',
  CLOSED: 'closed',
}

export function TicketStatusBadge({ status }: { status: TicketStatus }) {
  const t = useTranslate()
  return <span className="ticket-badge ticket-status-badge" data-tone={statusTone[status]}>{t(ticketStatusLabels[status])}</span>
}

export function TicketPriorityBadge({ priority }: { priority: TicketPriority }) {
  const t = useTranslate()
  return <span className="ticket-badge" data-tone={priority.toLowerCase()}>{t(ticketPriorityLabels[priority])}</span>
}
