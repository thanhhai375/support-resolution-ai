import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { useAuth } from '../auth/AuthProvider'
import { isCopilotDemo } from '../services/copilotService'
import { createTicket as createTicketApi, deleteTicketApi, getTicketOptions, getTickets } from '../services/ticketService'
import type { CreateTicketInput, TicketOptions } from '../services/ticketService'
import type { Ticket } from '../types/ticket'
import { isEscalatedStatus, isResolvedStatus, UNKNOWN_TICKET_DEVICE } from '../types/ticket'

function isTicket(value: unknown): value is Ticket {
  if (typeof value !== 'object' || value === null) return false
  const ticket = value as Record<string, unknown>
  return typeof ticket.id === 'string'
    && typeof ticket.title === 'string'
    && typeof ticket.customerName === 'string'
    && ([
  'PENDING_REVIEW',
  'PROCESSING',
  'HAZARD_ESCALATED',
  'RESOLVED',
  'AI_SOLVED',
  'ESCALATED',
  'CLOSED',
] as string[]).includes(String(ticket.status))
    && (ticket.priority === 'LOW' || ticket.priority === 'MEDIUM' || ticket.priority === 'HIGH' || ticket.priority === 'URGENT')
    && typeof ticket.createdAt === 'string'
    && (ticket.device === undefined || typeof ticket.device === 'string')
    && (ticket.safetyLabel === undefined || typeof ticket.safetyLabel === 'boolean')
    && (ticket.responseTimeMinutes === null || typeof ticket.responseTimeMinutes === 'number')
}


function useTicketState() {
  const { token } = useAuth()
  const demo = isCopilotDemo(token)
  const [ticketRecords, setTickets] = useState<Ticket[]>([])
  const [ticketsReady, setTicketsReady] = useState(false)
  const [loading, setLoading] = useState(true)
  const [ticketLoadFailed, setTicketLoadFailed] = useState(false)
  const [dataSource, setDataSource] = useState<'api' | 'mock'>('mock')
  const [errorMessage, setErrorMessage] = useState('')
  const [notice, setNotice] = useState('')
  const [optionsAttempt, setOptionsAttempt] = useState(0)
  const [optionsResult, setOptionsResult] = useState<{ token: string; options?: TicketOptions; error?: string } | null>(null)
  const currentOptions = optionsResult?.token === token ? optionsResult : null
  const ticketOptions = currentOptions?.options
  const optionsError = currentOptions?.error
  const shouldLoadOptions = Boolean(token) && (!demo || optionsAttempt > 0)
  const optionsLoading = shouldLoadOptions && !currentOptions

  useEffect(() => {
    if (!token || !shouldLoadOptions) return
    let active = true
    getTicketOptions(token).then(options => {
      if (active) setOptionsResult({ token, options })
    }).catch(() => {
      if (active) setOptionsResult({ token, error: 'Không tải được danh sách sản phẩm và danh mục.' })
    })
    return () => { active = false }
  }, [token, shouldLoadOptions, optionsAttempt])

  function reloadTicketOptions() {
    setOptionsResult(null)
    setOptionsAttempt(attempt => attempt + 1)
  }

  const tickets = useMemo(() => {
    if (!ticketOptions?.products.length) return ticketRecords
    const productNames = new Map(ticketOptions.products.map(product => [product.id, product.name]))
    return ticketRecords.map(ticket => {
      const device = ticket.productId ? productNames.get(ticket.productId) : undefined
      return device && device !== ticket.device ? { ...ticket, device } : ticket
    })
  }, [ticketOptions, ticketRecords])

  function getDeviceLabel(ticket: Ticket) {
    if (ticket.device !== UNKNOWN_TICKET_DEVICE || !ticket.productId) return ticket.device
    if (optionsLoading) return 'Đang tải tên thiết bị…'
    return optionsError ? 'Chưa tải được tên thiết bị' : UNKNOWN_TICKET_DEVICE
  }

  // Keep ticket state alive while navigating within the protected workspace.
  useEffect(() => {
    let isMounted = true

    async function loadTickets() {
      setLoading(true)

      try {
        const result = await getTickets()

        if (isMounted) {
          let initialTickets = result.tickets
          // Chỉ khôi phục dữ liệu đã lưu khi đang dùng Mock; API thật luôn là nguồn ưu tiên.
          if (result.source === 'mock') {
            try {
              const saved = localStorage.getItem('support-ai-demo-tickets-v3')
              if (saved) {
                const parsed: unknown = JSON.parse(saved)
              if (Array.isArray(parsed)) initialTickets = parsed.filter(isTicket).map(ticket => ({ ...ticket, device: ticket.device ?? UNKNOWN_TICKET_DEVICE, safetyLabel: ticket.safetyLabel ?? false }))
              }
            } catch { /* Bỏ qua dữ liệu local bị lỗi định dạng */ }
          }
          setTickets(initialTickets)
          setTicketsReady(true)
          setDataSource(result.source)

          setErrorMessage(
            result.source === 'mock'
              ? 'Backend chưa kết nối được. Đang hiển thị dữ liệu mẫu để bạn tiếp tục phát triển giao diện.'
              : ''
          )
        }
      } catch {
        if (isMounted) {
          setTicketLoadFailed(true)
          setErrorMessage('Không thể tải dữ liệu ticket.')
        }
      } finally {
        if (isMounted) {
          setLoading(false)
        }
      }
    }

    void loadTickets()

    return () => {
      isMounted = false
    }
  }, [])

  useEffect(() => {
    if (!ticketsReady || dataSource !== 'mock') return
    try { localStorage.setItem('support-ai-demo-tickets-v3', JSON.stringify(ticketRecords)) }
    catch { setNotice('Không thể lưu dữ liệu trên trình duyệt. Bộ nhớ có thể đã đầy.') }
  }, [ticketRecords, ticketsReady, dataSource])

  async function createTicket(input: CreateTicketInput) {
  try {
    setErrorMessage('')

    const created = await createTicketApi(input)

    setTickets(current => [created, ...current])
    setNotice(`Đã tạo ticket ${created.id} thành công.`)
  } catch (error) {
  const message = error instanceof Error
    ? error.message
    : 'Không thể tạo ticket.'

  setErrorMessage(message)
  console.error('Lỗi tạo ticket:', error)

  throw error
}
}


  // Đồng bộ dữ liệu chi tiết từ Backend
  const syncTicketDetail = useCallback((detail: Ticket) => {
    if (!detail.backendId) return

    setTickets(current =>
      current.map(item =>
        item.backendId === detail.backendId
          ? {
              ...item,
              ...detail,
              id: item.id,
              createdAt: detail.createdAt || item.createdAt,
              productId: detail.productId ?? item.productId,
              device: detail.device === UNKNOWN_TICKET_DEVICE && (!detail.productId || detail.productId === item.productId)
                ? item.device
                : detail.device,
              replies: item.replies,
              responseTimeMinutes:
                detail.responseTimeMinutes ?? item.responseTimeMinutes,
            }
          : item
      )
    )
  }, [])

  function updateTicket(updated: Ticket) {
    setTickets(current => current.map(ticket => ticket.id === updated.id ? updated : ticket))
    setNotice(`Đã cập nhật ticket ${updated.id}.`)
  }

  async function deleteTicket(ticket: Ticket) {
    if (dataSource === 'api') {
      if (!ticket.backendId) throw new Error('Ticket thiếu UUID từ Backend.')
      await deleteTicketApi(ticket.backendId)
    }
    setTickets(current => current.filter(item => item.id !== ticket.id))
    setNotice(`Đã xóa ticket ${ticket.id}.`)
  }


  const metrics = useMemo(() => {
    const total = ticketRecords.length
    const pendingReview = ticketRecords.filter(ticket => ticket.status === 'PENDING_REVIEW').length
    const safetyAlerts = ticketRecords.filter(ticket => ticket.safetyLabel).length
    const escalated = ticketRecords.filter(ticket => isEscalatedStatus(ticket.status)).length
    const resolved = ticketRecords.filter(ticket => isResolvedStatus(ticket.status)).length

    return {
      total,
      pendingReview,
      safetyAlerts,
      escalated,
      resolved,
    }
  }, [ticketRecords])
  return {
    tickets,
    loading,
    dataSource,
    demo,
    ticketOptions,
    optionsLoading,
    optionsError,
    reloadTicketOptions,
    getDeviceLabel,
    ticketLoadFailed,
    errorMessage,
    metrics,
    createTicket,
    updateTicket,
    deleteTicket,
    syncTicketDetail,
    notice,
    setNotice
  }

}
const TicketsContext = createContext<ReturnType<typeof useTicketState> | null>(null)
export function TicketsProvider({ children }: { children: ReactNode }) {
  const value = useTicketState()
  return <TicketsContext.Provider value={value}>{children}</TicketsContext.Provider>
}
export function useTickets() {
  const context = useContext(TicketsContext)
  if (!context) throw new Error('useTickets requires TicketsProvider')
  return context
}
