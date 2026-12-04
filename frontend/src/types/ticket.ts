export type TicketStatus =
  | 'PENDING_REVIEW'
  | 'PROCESSING'
  | 'HAZARD_ESCALATED'
  | 'RESOLVED'
  // Giữ tương thích với dữ liệu cũ nếu backend vẫn trả các trạng thái này.
  | 'AI_SOLVED'
  | 'ESCALATED'
  | 'CLOSED'

export type TicketPriority = 'LOW' | 'MEDIUM' | 'HIGH' | 'URGENT'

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
  title: string
  customerName: string
  status: TicketStatus
  priority: TicketPriority
  createdAt: string
  responseTimeMinutes: number | null
  device: string
  // Nhãn an toàn độc lập với trạng thái xử lý và mức ưu tiên.
  safetyLabel: boolean
  serialNumber?: string
  hazardReason?: string
  description?: string
  assignee?: string
  replies?: TicketNote[]
}

export interface TicketApiResponse {
  data?: unknown
}

export const UNKNOWN_TICKET_DEVICE = 'Chưa xác định'

export function isResolvedStatus(status: TicketStatus): boolean {
  return status === 'RESOLVED'
    || status === 'AI_SOLVED'
    || status === 'CLOSED'
}

export function isEscalatedStatus(status: TicketStatus): boolean {
  return status === 'HAZARD_ESCALATED' || status === 'ESCALATED'
}
