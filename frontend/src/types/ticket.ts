export type TicketStatus =
  | 'OPEN'
  | 'PENDING_REVIEW'
  | 'PROCESSING'
  | 'HAZARD_ESCALATED'
  | 'RESOLVED'
  | 'ESCALATED'
  | 'CLOSED'

// Legacy data must still reach the Copilot guards, but cannot be submitted as a status.
export type ReadTicketStatus = TicketStatus | 'AI_SOLVED'

export type TicketPriority = 'LOW' | 'MEDIUM' | 'HIGH' | 'URGENT'

export const ticketStatusLabels: Record<ReadTicketStatus, string> = {
  OPEN: 'Đang mở',
  AI_SOLVED: 'Chưa xác minh',
  PENDING_REVIEW: 'Chờ duyệt',
  PROCESSING: 'Đang xử lý',
  HAZARD_ESCALATED: 'Đã chuyển cấp',
  RESOLVED: 'Đã giải quyết',
  ESCALATED: 'Đã chuyển cấp',
  CLOSED: 'Đã đóng',
}

export const ticketPriorityLabels: Record<TicketPriority, string> = {
  LOW: 'Thấp',
  MEDIUM: 'Trung bình',
  HIGH: 'Cao',
  URGENT: 'Khẩn cấp',
}

export interface TicketNote {
  id: string
  content: string
  createdAt: string
  author?: string
}

export interface Ticket {
  id: string
  backendId?: string
  productId?: string
  model?: string
  title: string
  customerName: string
  status: ReadTicketStatus
  priority: TicketPriority
  createdAt: string
  responseTimeMinutes: number | null
  device: string
  // Nhãn an toàn độc lập với trạng thái xử lý và mức ưu tiên.
  safetyLabel: boolean
  serialNumber?: string
  firmwareVersion?: string
  intendedRecipient?: string
  hazardReason?: string
  description?: string
  assignee?: string
  replies?: TicketNote[]
}

export interface TicketApiResponse {
  data?: unknown
}

export const UNKNOWN_TICKET_DEVICE = 'Chưa xác định'

export function isResolvedStatus(status: ReadTicketStatus): boolean {
  return status === 'RESOLVED'
}

// Preserve the legacy Copilot action guard without treating it as a resolution.
export function isFinalForCopilot(status: ReadTicketStatus): boolean {
  return isResolvedStatus(status) || status === 'CLOSED' || status === 'AI_SOLVED'
}

export function isEscalatedStatus(status: ReadTicketStatus): boolean {
  return status === 'HAZARD_ESCALATED' || status === 'ESCALATED'
}
