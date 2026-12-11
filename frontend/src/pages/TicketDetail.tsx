import { Check, ArrowLeft, Bot, ClipboardCheck, Headset, Info, MessageSquare, Send, ShieldAlert, Sparkles, Trash2, UserRound } from 'lucide-react'
import WorkspaceState from '../components/WorkspaceState'
import ReviewApprovalPanel from '../components/ReviewApprovalPanel'
import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useTickets } from '../context/TicketsProvider'
import type { Ticket, TicketNote, TicketPriority, TicketStatus } from '../types/ticket'
import { isEscalatedStatus } from '../types/ticket'
import { useAuth } from '../auth/AuthProvider'
import {
  getTicketDetail,
  updateTicketApi,
  createTicketNote, getTicketNotes
} from '../services/ticketService'

import type { UpdateTicketInput } from '../services/ticketService'

const statuses: Partial<Record<TicketStatus, string>> = {
  PENDING_REVIEW: 'Chờ duyệt',
  PROCESSING: 'Đang xử lý',
  HAZARD_ESCALATED: 'Đã chuyển cấp',
  RESOLVED: 'Đã giải quyết',
  CLOSED: 'Đã đóng',
}
const normalizeStatus = (status: TicketStatus): TicketStatus => {
  if (status === 'ESCALATED') return 'HAZARD_ESCALATED'
  if (status === 'AI_SOLVED') return 'RESOLVED'
  return status
}
function statusClass(status: TicketStatus) {
  if (status === 'RESOLVED' || status === 'AI_SOLVED') return 'resolved'
  if (isEscalatedStatus(status)) return 'hazard'
  if (status === 'CLOSED') return 'closed'
  return status === 'PENDING_REVIEW' ? 'pending' : 'processing'
}
const priorities: Record<TicketPriority, string> = { LOW: 'Thấp', MEDIUM: 'Trung bình', HIGH: 'Cao', URGENT: 'Khẩn cấp' }

function TicketOverview({ ticket }: { ticket: Ticket }) {
  return (
    <>
      <nav className="ticket-breadcrumb" aria-label="Vị trí hiện tại">
        <Link to="/tickets"><ArrowLeft size={16} aria-hidden="true" /> Danh sách ticket</Link>
        <span className="enterprise-breadcrumb-id" aria-current="page">{ticket.id}</span>
      </nav>

      <header className="ticket-detail-heading panel motion-content-ready">
        <h1>{ticket.title}</h1>
        <div className="ticket-meta">
          <span className={`status status-${statusClass(ticket.status)}`}>
            {statuses[normalizeStatus(ticket.status)]}
          </span>
          <span className={`priority priority-${ticket.priority.toLowerCase()}`}>
            Ưu tiên {priorities[ticket.priority].toLocaleLowerCase('vi')}
          </span>
          <span>
            Tạo bởi {ticket.customerName} · <time dateTime={ticket.createdAt}>{new Date(ticket.createdAt).toLocaleString('vi-VN')}</time>
          </span>
        </div>
      </header>

      {ticket.safetyLabel && (
        <section className="safety-alert-panel" aria-labelledby="ticket-safety-title">
          <ShieldAlert size={24} aria-hidden="true" />
          <div>
            <h2 id="ticket-safety-title">Cảnh báo an toàn khẩn cấp</h2>
            <p>
              {ticket.hazardReason?.trim()
                || 'Chưa có mô tả nguy cơ đầy đủ. Cần xác minh tình trạng an toàn của thiết bị trước khi hướng dẫn khách hàng tiếp tục vận hành.'}
            </p>
          </div>
        </section>
      )}
    </>
  )
}

export default function TicketDetail() {
  const { ticketId } = useParams()
  return <TicketDetailContent key={ticketId} ticketId={ticketId} />
}

function TicketDetailContent({ ticketId }: { ticketId?: string }) {
  const {
    tickets,
    loading,
    dataSource,
    ticketLoadFailed,
    updateTicket,
    deleteTicket,
    syncTicketDetail,
    getDeviceLabel
  } = useTickets()
  const navigate = useNavigate()
  const { role } = useAuth()

  const canDelete =
  role === 'MANAGER' || role === 'ADMIN'
  const ticket = tickets.find(item => item.id === ticketId)
  const [outcomeRefresh, setOutcomeRefresh] = useState(0)
  const [suggestionBlocked, setSuggestionBlocked] = useState(true)
  const [reply, setReply] = useState('')
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [deletingTicket, setDeletingTicket] = useState(false)
  const [deleteError, setDeleteError] = useState('')
  const [checkedFacts, setCheckedFacts] = useState<string[]>([])
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState('')
  const [savingTicket, setSavingTicket] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [saveSuccess, setSaveSuccess] = useState('')

  const [notes, setNotes] = useState<TicketNote[]>([])
  const [notePending, setNotePending] = useState(false)
  const [noteError, setNoteError] = useState('')
  const backendId = ticket?.backendId
  useEffect(() => {
    if (!backendId || dataSource !== 'api') return
    let active = true
    setNotePending(true)
    getTicketNotes(backendId).then(value => {
      if (active) setNotes(value)
    }).catch((cause: unknown) => {
      if (active) setNoteError(cause instanceof Error ? cause.message : 'Không thể tải ghi chú.')
    }).finally(() => {
      if (active) setNotePending(false)
    })
    return () => { active = false }
  }, [backendId, dataSource])

  useEffect(() => {
    let cancelled = false

    setDetailError('')
    setDetailLoading(false)

    if (!backendId || dataSource !== 'api') return

    setDetailLoading(true)

    async function loadTicketDetail(id: string) {
      try {
        const detail = await getTicketDetail(id)

        if (!cancelled) {
          syncTicketDetail(detail)
        }
      } catch (error) {
        if (!cancelled) {
          setDetailError(
            error instanceof Error
              ? error.message
              : 'Không thể tải chi tiết ticket.'
          )
        }
      } finally {
        if (!cancelled) {
          setDetailLoading(false)
        }
      }
    }

    void loadTicketDetail(backendId)

    return () => {
      cancelled = true
    }
  }, [backendId, dataSource, syncTicketDetail])

const missingFacts = [
  'Model thiết bị',
  'Số sê-ri',
  'Nhiệt độ thiết bị hiện tại',
  'Thời điểm xảy ra sự cố'
]

function toggleFact(fact: string) {
  setCheckedFacts(current =>
    current.includes(fact)
      ? current.filter(item => item !== fact)
      : [...current, fact]
  )
}
  if (loading || detailLoading) {
    return (
      <div className="enterprise-page enterprise-detail">
        <p className="sr-only" role="status">Đang tải chi tiết ticket</p>
        {ticket ? <TicketOverview key="overview" ticket={ticket} /> : <div className="panel ticket-detail-heading detail-skeleton" aria-hidden="true">
          <span className="motion-skeleton skeleton-title" />
          <span className="motion-skeleton skeleton-short" />
        </div>}
        <div className="ticket-detail-layout ticket-detail-loading-panels" aria-hidden="true">
          {[0, 1].map(column => <div className="panel detail-skeleton" key={column}>
            <span className="motion-skeleton skeleton-short" />
            <span className="motion-skeleton skeleton-content" />
            <span className="motion-skeleton skeleton-content" />
          </div>)}
        </div>
      </div>
    )
  }

  if (!ticket) {
    return (
      <div className="enterprise-page">
        <WorkspaceState
          status={ticketLoadFailed ? 'error' : 'empty'}
          title={ticketLoadFailed ? 'Không tải được dữ liệu ticket' : 'Không tìm thấy ticket'}
          description={ticketLoadFailed ? 'Tải lại trang để thử kết nối lại với API.' : 'Ticket này không có trong nguồn dữ liệu hiện tại.'}
        >
          <Link to="/tickets" className="secondary-button"><ArrowLeft size={16} aria-hidden="true" /> Về danh sách ticket</Link>
        </WorkspaceState>
      </div>
    )
  }

  const replies = dataSource === 'mock' ? ticket.replies ?? [] : notes


  async function saveTicketChanges(input: UpdateTicketInput) {
    if (!ticket || savingTicket) return

    setSaveError('')
    setSaveSuccess('')

    if (dataSource !== 'api' || !ticket.backendId) {
      setSaveError(
        'Chưa kết nối được Backend để cập nhật ticket.'
      )
      return
    }

    setSavingTicket(true)

    try {
      const updated = await updateTicketApi(
        ticket.backendId,
        input
      )

      syncTicketDetail(updated)
      setOutcomeRefresh(value => value + 1)

      setSaveSuccess('Đã lưu thay đổi ticket vào Backend.')
    } catch (error) {
      setSaveError(
        error instanceof Error
          ? error.message
          : 'Không thể cập nhật ticket.'
      )
    } finally {
      setSavingTicket(false)
    }
  }


  async function handleDeleteTicket() {
    if (!ticket || deletingTicket || savingTicket || !canDelete) return

    setDeleteError('')

    setDeletingTicket(true)

    try {
      await deleteTicket(ticket)

      navigate('/tickets', { replace: true })
    } catch (error) {
      setDeleteError(
        error instanceof Error
          ? error.message
          : 'Không thể xóa ticket.'
      )
    } finally {
      setDeletingTicket(false)
    }
  }

  async function sendReply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!ticket || !reply.trim() || notePending) return
    setNoteError('')
    setNotePending(true)
    try {
      if (dataSource === 'mock') {
        updateTicket({ ...ticket, replies: [...replies, { id: crypto.randomUUID(), content: reply.trim(), createdAt: new Date().toISOString() }] })
      } else {
        if (!backendId) throw new Error('Ticket thiếu UUID từ Backend.')
        const note = await createTicketNote(backendId, reply.trim())
        setNotes(current => [...current, note])
        setOutcomeRefresh(value => value + 1)
      }
      setReply('')
    } catch (cause) {
      setNoteError(cause instanceof Error ? cause.message : 'Không thể lưu ghi chú.')
    } finally {
      setNotePending(false)
    }
  }

return <div className="enterprise-page enterprise-detail">
  {detailError && (
    <WorkspaceState status="error" title="Không thể đồng bộ chi tiết ticket" description={`${detailError} Đang hiển thị thông tin từ danh sách ticket.`} compact />
  )}

  <TicketOverview key="overview" ticket={ticket} />

  <div className="ticket-detail-layout">
    <section className="panel ticket-conversation">
      <div className="enterprise-section-heading">
        <h2 className="enterprise-icon-title"><MessageSquare size={18} aria-hidden="true" /> Lịch sử trao đổi</h2>
        <span className="enterprise-tag">{replies.length + 1} tin nhắn</span>
      </div>
      <div className="conversation-history motion-content-ready" aria-live="polite">
        <article className="message customer-message">
          <span className="message-avatar"><UserRound size={17} aria-hidden="true" /></span>
          <div className="message-content">
            <small>
              {ticket.customerName} • {new Date(ticket.createdAt).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}
            </small>
            <p>{ticket.description || ticket.title}</p>
          </div>
        </article>

        {replies.map(message => (
          <article className="message agent-message" key={message.id}>
            <span className="message-avatar"><Headset size={17} aria-hidden="true" /></span>
            <div className="message-content">
              <small>
                {message.author ?? 'Nhân viên hỗ trợ'} • {new Date(message.createdAt).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}
              </small>
              <p>{message.content}</p>
            </div>
          </article>
        ))}
      </div>
      <form className="reply-form" onSubmit={sendReply}>
        {noteError && <p role="alert" className="enterprise-feedback is-error">{noteError}</p>}
        <label className="field-label" htmlFor="ticket-reply">
          Nội dung phản hồi
        </label>
        <textarea
          id="ticket-reply"
          placeholder="Nhập nội dung phản hồi..."
          value={reply}
          onChange={event => setReply(event.target.value)}
          required
          maxLength={4000}
          disabled={notePending}
        />
        <button className="primary-button" disabled={notePending || !reply.trim()}>
          <Send size={16} aria-hidden="true" /> {dataSource === 'mock' ? 'Gửi phản hồi demo' : 'Lưu ghi chú nội bộ'}
        </button>
      </form>
    </section>

    <aside className="ticket-detail-side">
      <ReviewApprovalPanel
        key={ticket.id}
        ticket={ticket}
        refreshVersion={outcomeRefresh}
        onSuggestionBlocked={setSuggestionBlocked}
        onApproved={async () => {
          if (!ticket.backendId || dataSource !== 'api') return
          syncTicketDetail(await getTicketDetail(ticket.backendId))
        }}
      />
      <section className="panel ticket-suggestion">
        <h2 className="enterprise-icon-title"><Bot size={18} aria-hidden="true" /> Đề xuất xử lý</h2>
        <p>Kiểm tra thông tin yêu cầu và xác nhận tình trạng với khách hàng trước khi thực hiện.</p>
        <ol>
          <li>Xem lại nội dung và lịch sử trao đổi.</li>
          <li>Xác định nguyên nhân và mức độ ưu tiên.</li>
          <li>Gửi phản hồi hướng dẫn cho khách hàng.</li>
        </ol>
        <button
          className="primary-button"
          disabled={suggestionBlocked}
          onClick={() => {
            if (suggestionBlocked) return
            setReply(`Chào bạn, mình đã tiếp nhận yêu cầu "${ticket.title}" và sẽ kiểm tra để hỗ trợ bạn. Bạn vui lòng cung cấp thêm thông tin về tình trạng đang gặp nhé.`)
          }}
        >
          <Sparkles size={16} aria-hidden="true" /> Dùng gợi ý
        </button>
        <small>Gợi ý minh họa • Nhân viên cần kiểm tra trước khi gửi.</small>
      </section>
    </aside>

    <div className="ticket-detail-main">
      <section className="panel ticket-checklist">
        <h2 className="enterprise-icon-title"><ClipboardCheck size={18} aria-hidden="true" /> Thông tin cần xác minh</h2>
        <p className="missing-facts-progress">
          Đã xác minh {checkedFacts.length}/{missingFacts.length} thông tin
        </p>

        <progress max={missingFacts.length} value={checkedFacts.length} aria-label="Tiến độ xác minh" />
        <div className="missing-facts-grid">
          {missingFacts.map(fact => (
            <label className="missing-fact-item" key={fact}>
              <input
                type="checkbox"
                checked={checkedFacts.includes(fact)}
                onChange={() => toggleFact(fact)}
              />
              <span className="checklist-mark" aria-hidden="true"><Check size={12} strokeWidth={2.7} /></span>
              <span>{fact}</span>
            </label>
          ))}
        </div>
      </section>
      <section className="panel ticket-properties">
        <h2 className="enterprise-icon-title"><Info size={18} aria-hidden="true" /> Thông tin ticket</h2>
        <dl>
          <dt>Người phụ trách</dt>
          <dd>{ticket.assignee || 'Chưa phân công'}</dd>

          <dt>Khách hàng</dt>
          <dd>{ticket.customerName}</dd>

          <dt>Nhóm thiết bị</dt>
          <dd>{getDeviceLabel(ticket)}</dd>

          <dt>Model</dt>
          <dd>Chưa cung cấp</dd>

          <dt>Số sê-ri</dt>
          <dd>{ticket.serialNumber || 'Chưa cung cấp'}</dd>

          <dt>Nhãn an toàn</dt>
          <dd>{ticket.safetyLabel ? 'Có cảnh báo' : 'Không có cảnh báo'}</dd>

          <dt>Ngày tiếp nhận</dt>
          <dd>{new Date(ticket.createdAt).toLocaleDateString('vi-VN')}</dd>
        </dl>
        <div className="ticket-controls">
          <label className="field-label">
            Trạng thái
            <select
              aria-label="Trạng thái"
              value={normalizeStatus(ticket.status)}
              disabled={
                savingTicket ||
                dataSource !== 'api' ||
                !ticket.backendId
              }
              onChange={event =>
                void saveTicketChanges({
                  status: event.target.value as TicketStatus
                })
              }
            >
              {Object.entries(statuses).map(([key, label]) => (
                <option
                  key={key}
                  value={key}
                  disabled={key === 'HAZARD_ESCALATED'}
                >
                  {label}
                </option>
              ))}
            </select>
          </label>

          <label className="field-label">
            Mức ưu tiên
            <select
              aria-label="Mức ưu tiên"
              value={ticket.priority}
              disabled={
                savingTicket ||
                dataSource !== 'api' ||
                !ticket.backendId
              }
              onChange={event =>
                void saveTicketChanges({
                  priority: event.target.value as TicketPriority
                })
              }
            >
              {Object.entries(priorities).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>

          {savingTicket && (
            <p role="status" className="enterprise-feedback">
              Đang lưu thay đổi...
            </p>
          )}

          {saveSuccess && (
            <p role="status" className="enterprise-feedback is-success">
              {saveSuccess}
            </p>
          )}

          {saveError && (
            <p role="alert" className="enterprise-feedback is-error">
              {saveError}
            </p>
          )}

          {(dataSource !== 'api' || !ticket.backendId) && (
            <small>
              Cần kết nối Backend để cập nhật trạng thái và mức ưu tiên.
            </small>
          )}
        </div>
      </section>
    </div>
  </div>

  <div className="detail-footer">
    <span>
      Trạng thái và mức ưu tiên được lưu qua API.
      Phản hồi hiện chỉ được xử lý cục bộ.
    </span>

    {deleteError && (
      <p role="alert" className="enterprise-feedback is-error">
        {deleteError}
      </p>
    )}

    {canDelete && (
      confirmDelete ? (
        <div>
          <span>
            Bạn có chắc chắn muốn xóa ticket này?
            Thao tác này không thể hoàn tác.
          </span>

          <button
            className="danger-button"
            disabled={deletingTicket || savingTicket}
            onClick={() => void handleDeleteTicket()}
          >
            {deletingTicket
              ? 'Đang xóa...'
              : 'Xác nhận xóa'}
          </button>

          <button
            className="secondary-button"
            disabled={deletingTicket}
            onClick={() => {
              setConfirmDelete(false)
              setDeleteError('')
            }}
          >
            Hủy
          </button>
        </div>
      ) : (
        <button
          className="danger-ghost"
          disabled={
            deletingTicket ||
            savingTicket ||
            dataSource !== 'api' ||
            !ticket.backendId
          }
          onClick={() => setConfirmDelete(true)}
        >
          <Trash2 size={16} aria-hidden="true" /> Xóa ticket
        </button>
      )
    )}
  </div>

</div>

}
