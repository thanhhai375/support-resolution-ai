import ReviewApprovalPanel from '../components/ReviewApprovalPanel'
import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useTickets } from '../context/TicketsProvider'
import type { TicketNote, TicketPriority, TicketStatus } from '../types/ticket'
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
  HAZARD_ESCALATED: 'Cảnh báo khẩn cấp',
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
  if (status === 'HAZARD_ESCALATED' || status === 'ESCALATED') return 'hazard'
  return status === 'PENDING_REVIEW' ? 'pending' : 'processing'
}
const priorities: Record<TicketPriority, string> = { LOW: 'Thấp', MEDIUM: 'Trung bình', HIGH: 'Cao', URGENT: 'Khẩn cấp' }

export default function TicketDetail() {
  const { ticketId } = useParams()
  return <TicketDetailContent key={ticketId} ticketId={ticketId} />
}

function TicketDetailContent({ ticketId }: { ticketId?: string }) {
  const {
    tickets,
    loading,
    dataSource,
    updateTicket,
    deleteTicket,
    syncTicketDetail
  } = useTickets()
  const navigate = useNavigate()
  const { role } = useAuth()

  const canDelete =
  role === 'MANAGER' || role === 'ADMIN'
  const ticket = tickets.find(item => item.id === ticketId)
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
  'Số Serial',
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
  return <p role="status">Đang tải chi tiết ticket…</p>
}
  if (!ticket) return <section className="panel"><h1>Không tìm thấy ticket</h1><Link to="/tickets" className="text-link">Về danh sách ticket</Link></section>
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
      }
      setReply('')
    } catch (cause) {
      setNoteError(cause instanceof Error ? cause.message : 'Không thể lưu ghi chú.')
    } finally {
      setNotePending(false)
    }
  }

return <>
  {detailError && (
    <section className="panel" role="alert">
      <strong>Không thể đồng bộ chi tiết ticket</strong>
      <p>{detailError}</p>
      <small>
        Đang hiển thị dữ liệu từ danh sách ticket hiện tại.
      </small>
    </section>
  )}

  <div className="ticket-breadcrumb">
    <Link to="/tickets">Danh sách ticket</Link>
    <span>/</span>
    <span>{ticket.id}</span>
  </div>

  <div className="ticket-detail-heading">
    <h1>{ticket.title}</h1>
    <div className="ticket-meta">
      <span className={`status status-${statusClass(ticket.status)}`}>
        {statuses[ticket.status]}
      </span>
      <span className={`priority priority-${ticket.priority.toLowerCase()}`}>
        Ưu tiên {priorities[ticket.priority].toLocaleLowerCase('vi')}
      </span>
      <span>
        {ticket.id} • Tạo bởi {ticket.customerName} • {new Date(ticket.createdAt).toLocaleString('vi-VN')}
      </span>
    </div>
  </div>

  {ticket.safetyLabel && (
    <section className="safety-alert-panel">
      <h2>⚠ CẢNH BÁO AN TOÀN — KHẨN CẤP</h2>
      <p>
        {ticket.hazardReason?.trim() &&
          ticket.hazardReason.trim().toLowerCase() !== 'sdsd'
            ? ticket.hazardReason
            : 'Chưa có mô tả nguy cơ đầy đủ. Cần xác minh tình trạng an toàn của thiết bị trước khi hướng dẫn khách hàng tiếp tục vận hành.'}
                </p>
    </section>
  )}

  <div className="ticket-detail-layout">
    <div className="ticket-detail-main">
      <section className="panel conversation-panel">
        <h2>Lịch sử trao đổi</h2>
        <div className="conversation-history" aria-live="polite">
          <article className="message customer-message">
            <small>
              {ticket.customerName} • {new Date(ticket.createdAt).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}
            </small>
            <p>{ticket.description || ticket.title}</p>
          </article>

          {replies.map(message => (
            <article className="message agent-message" key={message.id}>
              <small>
                {message.author ?? 'Nhân viên hỗ trợ'} • {new Date(message.createdAt).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}
              </small>
              <p>{message.content}</p>
            </article>
          ))}
        </div>
      </section>



      <section className="missing-facts-panel">
        <h2>Thông tin cần xác minh</h2>
        <p className="missing-facts-progress">
          Đã xác minh {checkedFacts.length}/{missingFacts.length} thông tin
        </p>

        {missingFacts.map(fact => (
          <label className="missing-fact-item" key={fact}>
            <input
              type="checkbox"
              checked={checkedFacts.includes(fact)}
              onChange={() => toggleFact(fact)}
            />
            <span>{fact}</span>
          </label>
        ))}
      </section>

      <form className="reply-form" onSubmit={sendReply}>
        {noteError && <p role="alert">{noteError}</p>}
        <label className="sr-only" htmlFor="ticket-reply">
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
          {dataSource === 'mock' ? 'Gửi phản hồi demo' : 'Lưu ghi chú nội bộ'}
        </button>
      </form>
    </div>

    <aside className="ticket-detail-side">
      <ReviewApprovalPanel
        key={ticket.id}
        ticket={ticket}
        onApproved={() =>
          updateTicket({
            ...ticket,
            status: 'RESOLVED'
          })
        }
      />
      <section className="panel ticket-info">
        <h2>Thông tin ticket</h2>
        <dl>
          <dt>Người phụ trách</dt>
          <dd>{ticket.assignee || 'Chưa phân công'}</dd>

          <dt>Khách hàng</dt>
          <dd>{ticket.customerName}</dd>

          <dt>Nhóm thiết bị</dt>
          <dd>{ticket.device}</dd>

          <dt>Model</dt>
          <dd>Chưa cung cấp</dd>

          <dt>Serial Number</dt>
          <dd>{ticket.serialNumber || 'Chưa cung cấp'}</dd>

          <dt>Nhãn an toàn</dt>
          <dd>{ticket.safetyLabel ? 'Có cảnh báo' : 'Không có cảnh báo'}</dd>

          <dt>Ngày tiếp nhận</dt>
          <dd>{new Date(ticket.createdAt).toLocaleDateString('vi-VN')}</dd>
        </dl>
      </section>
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
        <p role="status" style={{ color: '#4568e8', fontSize: 13 }}>
          Đang lưu thay đổi...
        </p>
      )}

      {saveSuccess && (
        <p role="status" style={{ color: '#16865c', fontSize: 13 }}>
          {saveSuccess}
        </p>
      )}

      {saveError && (
        <p role="alert" style={{ color: '#dc4655', fontSize: 13 }}>
          {saveError}
        </p>
      )}

      {(dataSource !== 'api' || !ticket.backendId) && (
        <small>
          Cần kết nối Backend để cập nhật trạng thái và mức ưu tiên.
        </small>
      )}
      <section className="insight-panel ai-suggestion">
        <strong>AI ASSISTANT</strong>
        <h2>Đề xuất xử lý</h2>
        <p>Kiểm tra thông tin yêu cầu và xác nhận tình trạng với khách hàng trước khi thực hiện.</p>
        <ol>
          <li>Xem lại nội dung và lịch sử trao đổi.</li>
          <li>Xác định nguyên nhân và mức độ ưu tiên.</li>
          <li>Gửi phản hồi hướng dẫn cho khách hàng.</li>
        </ol>
        <button
          className="primary-button"
          onClick={() => setReply(`Chào bạn, mình đã tiếp nhận yêu cầu "${ticket.title}" và sẽ kiểm tra để hỗ trợ bạn. Bạn vui lòng cung cấp thêm thông tin về tình trạng đang gặp nhé.`)}
        >
          Dùng gợi ý
        </button>
        <small>Gợi ý minh họa • Nhân viên cần kiểm tra trước khi gửi.</small>
      </section>
    </aside>
  </div>

  <div className="detail-footer">
    <span>
      Trạng thái và mức ưu tiên được lưu qua API.
      Phản hồi hiện chỉ được xử lý cục bộ.
    </span>

    {deleteError && (
      <p role="alert" style={{ color: '#dc4655' }}>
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
          Xóa ticket
        </button>
      )
    )}
  </div>

</>

}
