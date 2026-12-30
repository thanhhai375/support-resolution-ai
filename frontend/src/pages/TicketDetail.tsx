import { useSettings, useTranslate } from '../preferences/settings'
import { Check, ArrowLeft, Bot, CalendarDays, ChartNoAxesColumnIncreasing, ClipboardCheck, Headset, Info, ListChecks, MessageSquare, Send, ShieldAlert, Sparkles, Ticket as TicketIcon, Trash2, UserRound } from 'lucide-react'
import WorkspaceState from '../components/WorkspaceState'
import ReviewApprovalPanel from '../components/ReviewApprovalPanel'
import { TicketPriorityBadge, TicketStatusBadge } from '../components/TicketBadge'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useTickets } from '../context/TicketsProvider'
import type { Ticket, TicketNote, TicketPriority, TicketStatus } from '../types/ticket'
import { ticketPriorityLabels } from '../types/ticket'
import { useAuth } from '../auth/AuthProvider'
import {
  getTicketDetail,
  updateTicketApi,
  createTicketNote, getTicketNotes
} from '../services/ticketService'

import type { UpdateTicketInput } from '../services/ticketService'
import { copilotSafetyDenial, escalateTicketWithoutCopilot, manualEscalationReason, type CopilotDraft } from '../services/copilotService'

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

function TicketRecordContext({ children }: { children: ReactNode }) {
  const t = useTranslate()
  const ref = useRef<HTMLElement>(null)
  const [fits, setFits] = useState(false)

  useEffect(() => {
    const panel = ref.current
    if (!panel) return

    function updateFit() {
      if (!panel) return
      const offset = Number.parseFloat(getComputedStyle(panel).top)
      setFits(panel.getBoundingClientRect().height + offset + 12 <= window.innerHeight)
    }

    const observer = new ResizeObserver(updateFit)
    observer.observe(panel)
    window.addEventListener('resize', updateFit)
    updateFit()
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', updateFit)
    }
  }, [])

  return <aside ref={ref} className="ticket-record-context" data-fits={fits} aria-label={t("Thông tin và xác minh ticket")}>{children}</aside>
}

function TicketReceivedTime({ value }: { value: string }) {
  const t = useTranslate()
  return value ? <time dateTime={value}>{new Date(value).toLocaleString('vi-VN')}</time> : <span>{t("Chưa có ngày tiếp nhận")}</span>
}

function TicketOverview({ ticket }: { ticket: Ticket }) {
  const english = useSettings().language === 'en'
  const t = useTranslate()
  return (
    <>
      <nav className="ticket-breadcrumb" aria-label={t("Vị trí hiện tại")}>
        <Link to="/tickets"><ArrowLeft size={16} aria-hidden="true" /> {t("Danh sách ticket")}</Link>
        <span className="enterprise-breadcrumb-id" aria-current="page">{ticket.id}</span>
      </nav>

      <header className="ticket-detail-heading panel ticket-record-header motion-content-ready">
        <span className="enterprise-icon"><TicketIcon size={25} aria-hidden="true" /></span>
        <div className="ticket-record-title">
          <span className="ticket-record-id">{ticket.id}</span>
          <h1>{ticket.title}</h1>
          <div className="ticket-record-meta">
            <span className="enterprise-inline"><UserRound size={15} aria-hidden="true" /> {ticket.customerName}</span>
            <span className="enterprise-inline"><CalendarDays size={15} aria-hidden="true" /> <TicketReceivedTime value={ticket.createdAt} /></span>
          </div>
        </div>
        <dl className="ticket-record-badges">
          <div><dt><ListChecks size={15} aria-hidden="true" /> {t("Trạng thái")}</dt><dd><TicketStatusBadge status={ticket.status} /></dd></div>
          <div><dt><ChartNoAxesColumnIncreasing size={15} aria-hidden="true" /> {t("Ưu tiên")}</dt><dd><TicketPriorityBadge priority={ticket.priority} /></dd></div>
        </dl>
      </header>

      {ticket.safetyLabel && (
        <section className="safety-alert-panel" aria-labelledby="ticket-safety-title">
          <ShieldAlert size={24} aria-hidden="true" />
          <div>
            <h2 id="ticket-safety-title">{t("Cảnh báo an toàn khẩn cấp")}</h2>
            <p>
              {english && ticket.hazardReason?.trim() === manualEscalationReason
                ? 'Staff requested manual emergency escalation without generating an AI response.'
                : ticket.hazardReason?.trim()
                || t('Chưa có mô tả nguy cơ đầy đủ. Cần xác minh tình trạng an toàn của thiết bị trước khi hướng dẫn khách hàng tiếp tục vận hành.')}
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
  const t = useTranslate()
  const english = useSettings().language === 'en'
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
  const { role, token } = useAuth()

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
  const [escalating, setEscalating] = useState(false)
  const [handoff, setHandoff] = useState<{ id: string; token: typeof token; route: CopilotDraft['emergencyRoute'] }>()
  const [escalationAccepted, setEscalationAccepted] = useState(false)
  const [escalationError, setEscalationError] = useState('')
  const escalationRequest = useRef(false)
  const canEscalate = role === 'STAFF' || role === 'ENGINEER'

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
        <p className="sr-only" role="status">{t("Đang tải chi tiết ticket")}</p>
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
          title={ticketLoadFailed ? t('Không tải được dữ liệu ticket') : t('Không tìm thấy ticket')}
          description={ticketLoadFailed ? t('Tải lại trang để thử kết nối lại với API.') : t('Ticket này không có trong nguồn dữ liệu hiện tại.')}
        >
          <Link to="/tickets" className="secondary-button"><ArrowLeft size={16} aria-hidden="true" /> {t("Về danh sách ticket")}</Link>
        </WorkspaceState>
      </div>
    )
  }

  const replies = dataSource === 'mock' ? ticket.replies ?? [] : notes
  const alreadyEscalated = ticket.safetyLabel || normalizeStatus(ticket.status) === 'HAZARD_ESCALATED'
  const ticketActive = !['RESOLVED', 'AI_SOLVED', 'CLOSED'].includes(ticket.status)
  const escalationPending = escalating || (escalationAccepted && !alreadyEscalated)

  async function emergencyEscalation() {
    if (!ticket || !canEscalate || !ticketActive || alreadyEscalated || escalationRequest.current || savingTicket || dataSource !== 'api' || !ticket.backendId) return
    escalationRequest.current = true
    setEscalating(true); setEscalationError('')
    try {
      if (!escalationAccepted) {
        const route = await escalateTicketWithoutCopilot(ticket, token)
        setHandoff({ id: ticket.backendId, token, route })
        setEscalationAccepted(true)
      }
      const updated = await getTicketDetail(ticket.backendId)
      if (!updated.safetyLabel || updated.priority !== 'URGENT') {
        throw new Error('Đã gửi yêu cầu nhưng chưa xác minh được trạng thái chuyển cấp. Hãy kiểm tra lại.')
      }
      syncTicketDetail(updated)
      setOutcomeRefresh(value => value + 1)
    } catch (cause) {
      const denial = copilotSafetyDenial(cause)
      setEscalationError(denial?.message ?? (cause instanceof Error ? cause.message : 'Không thể chuyển cấp khẩn.'))
    } finally {
      escalationRequest.current = false
      setEscalating(false)
    }
  }


  async function saveTicketChanges(input: UpdateTicketInput) {
    if (!ticket || savingTicket || escalationPending) return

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

return <div className="enterprise-page enterprise-detail workspace-page">
  {detailError && (
    <WorkspaceState status="error" title={t("Không thể đồng bộ chi tiết ticket")} description={t(`${t(detailError)} Đang hiển thị thông tin từ danh sách ticket.`)} compact />
  )}

  <TicketOverview key="overview" ticket={ticket} />

  {canEscalate && (ticketActive || alreadyEscalated) && <section className="panel" aria-label={t("Chuyển cấp khẩn")} style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 12, padding: '12px 16px' }}>
    <div style={{ display: 'grid', gap: 4, flex: '1 1 220px' }}>
      <strong className="enterprise-icon-title"><ShieldAlert size={20} aria-hidden="true" /> {alreadyEscalated ? t('Đã chuyển cấp khẩn') : t('Chuyển tuyến an toàn')}</strong>
      <span className="subtitle">{alreadyEscalated ? t('Cờ an toàn đã được ghi nhận. Chuyển xử lý chuyên trách, không cần sinh phản hồi AI.') : t('Ghi nhận cờ an toàn và ưu tiên khẩn cấp trực tiếp trên ticket.')}</span>
      {alreadyEscalated && <span>{t('Người phụ trách')}: {ticket.assignee && ticket.assignee !== 'Chưa phân công' ? ticket.assignee : t('Chưa phân công')}</span>}
    </div>
    {!alreadyEscalated && <button type="button" className="danger-button" style={{ whiteSpace: 'normal', minHeight: 44, padding: '8px 14px', fontWeight: 700 }}
      disabled={escalating || savingTicket || deletingTicket || !ticket.backendId || dataSource !== 'api'}
      onClick={() => void emergencyEscalation()}>
      <ShieldAlert size={18} aria-hidden="true" /> {escalating ? t('Đang chuyển cấp…') : escalationAccepted ? t('Kiểm tra lại chuyển cấp') : t('Chuyển cấp khẩn ngay (không cần đợi AI)')}
    </button>}
    {escalationError && <div role="alert" className="enterprise-notice is-error" style={{ width: '100%' }}><ShieldAlert size={18} aria-hidden="true" /><div>{t(escalationError)} <Link to="/knowledge-base">{t("Mở Kho tri thức tra cứu thủ công")}</Link></div></div>}
    {!alreadyEscalated && (!ticket.backendId || dataSource !== 'api') && <small className="ticket-action-hint">
      {english ? 'Emergency escalation requires a ticket connected to the backend.' : 'Cần ticket kết nối với Backend để chuyển cấp khẩn.'}
    </small>}
    {escalationAccepted && alreadyEscalated && <p role="status" className="enterprise-notice is-success" style={{ width: '100%' }}>{t("Backend đã xác nhận chuyển cấp khẩn và cập nhật mức ưu tiên.")}</p>}
  </section>}

  <div className="ticket-record-layout">
    <div className="ticket-record-primary">
      <section className="panel ticket-conversation" aria-labelledby="ticket-conversation-title">
        <div className="enterprise-section-heading">
          <h2 id="ticket-conversation-title" className="enterprise-icon-title"><MessageSquare size={18} aria-hidden="true" /> {t("Lịch sử trao đổi")}</h2>
          <span className="enterprise-tag">{replies.length + 1} {english && !replies.length ? 'message' : t("tin nhắn")}</span>
        </div>
        <div className="conversation-history motion-content-ready" aria-live="polite">
          <article className="message customer-message">
            <span className="message-avatar"><UserRound size={17} aria-hidden="true" /></span>
            <div className="message-content">
              <div className="ticket-message-heading">
                <strong>{ticket.customerName}</strong>
                <TicketReceivedTime value={ticket.createdAt} />
              </div>
              <p>{ticket.description || ticket.title}</p>
            </div>
          </article>

          {replies.map(message => (
            <article className="message agent-message" key={message.id}>
              <span className="message-avatar"><Headset size={17} aria-hidden="true" /></span>
              <div className="message-content">
                <div className="ticket-message-heading">
                  <strong>{message.author ?? t('Nhân viên hỗ trợ')}</strong>
                  <time dateTime={message.createdAt}>{new Date(message.createdAt).toLocaleString('vi-VN')}</time>
                </div>
                <p>{message.content}</p>
              </div>
            </article>
          ))}
        </div>
        <form className="reply-form" onSubmit={sendReply}>
          {noteError && <p role="alert" className="enterprise-feedback is-error">{t(noteError)}</p>}
          <label className="field-label" htmlFor="ticket-reply">
            {t("Nội dung phản hồi")}
          </label>
          {dataSource === 'api' && <small>{t("Ghi chú nội bộ được lưu trong ticket.")}</small>}
          <textarea
            id="ticket-reply"
            placeholder={t("Nhập nội dung phản hồi...")}
            value={reply}
            onChange={event => setReply(event.target.value)}
            required
            maxLength={4000}
            disabled={notePending}
          />
          {(notePending || !reply.trim()) && <small className="ticket-action-hint" id="ticket-note-hint">
            {notePending ? t('Đang xử lý…') : english ? 'Enter a message to continue.' : 'Nhập nội dung để tiếp tục.'}
          </small>}
          <button className="primary-button" aria-describedby={notePending || !reply.trim() ? 'ticket-note-hint' : undefined} disabled={notePending || !reply.trim()}>
            <Send size={16} aria-hidden="true" /> {dataSource === 'mock' ? t('Gửi phản hồi demo') : t('Lưu ghi chú nội bộ')}
          </button>
        </form>
      </section>

      <ReviewApprovalPanel
        key={ticket.id}
        ticket={ticket}
        refreshVersion={outcomeRefresh}
        escalationPending={escalationPending}
        handoff={alreadyEscalated && handoff && handoff.id === ticket.backendId && handoff.token === token ? handoff.route : undefined}
        onSuggestionBlocked={setSuggestionBlocked}
        onApproved={async () => {
          if (!ticket.backendId || dataSource !== 'api') return
          syncTicketDetail(await getTicketDetail(ticket.backendId))
        }}
      />
    </div>
    <TicketRecordContext>
      <section className="panel ticket-properties">
        <h2 className="enterprise-icon-title"><Info size={18} aria-hidden="true" /> {t("Thông tin ticket")}</h2>
        <dl>
          <dt>{t("Người phụ trách")}</dt>
          <dd>{ticket.assignee && ticket.assignee !== 'Chưa phân công' ? ticket.assignee : t('Chưa phân công')}</dd>

          <dt>{t("Khách hàng")}</dt>
          <dd>{ticket.customerName}</dd>

          <dt>{t("Nhóm thiết bị")}</dt>
          <dd>{t(getDeviceLabel(ticket))}</dd>

          <dt>Model</dt>
          <dd>{t("Chưa cung cấp")}</dd>

          <dt>{t("Số sê-ri")}</dt>
          <dd>{ticket.serialNumber || t('Chưa cung cấp')}</dd>

          <dt>{t("Nhãn an toàn")}</dt>
          <dd>{ticket.safetyLabel ? <span className="ticket-badge" data-tone="danger"><ShieldAlert size={14} aria-hidden="true" /> {t('Có cảnh báo')}</span> : t('Không có cảnh báo')}</dd>

          <dt>{t("Ngày tiếp nhận")}</dt>
          <dd>{ticket.createdAt ? new Date(ticket.createdAt).toLocaleDateString('vi-VN') : t('Chưa có ngày tiếp nhận')}</dd>
        </dl>
        <div className="ticket-controls">
          <label className="field-label">
            {t("Trạng thái")}
            <select
              aria-label={t("Trạng thái")}
              value={normalizeStatus(ticket.status)}
              disabled={
                savingTicket || escalationPending ||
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
                  {t(label)}
                </option>
              ))}
            </select>
          </label>

          <label className="field-label">
            {t("Mức ưu tiên")}
            <select
              aria-label={t("Mức ưu tiên")}
              value={ticket.priority}
              disabled={
                savingTicket || escalationPending ||
                dataSource !== 'api' ||
                !ticket.backendId
              }
              onChange={event =>
                void saveTicketChanges({
                  priority: event.target.value as TicketPriority
                })
              }
            >
              {Object.entries(ticketPriorityLabels).map(([key, label]) => (
                <option key={key} value={key}>
                  {t(label)}
                </option>
              ))}
            </select>
          </label>

          {escalationPending && <small className="ticket-action-hint">
            {english ? 'Updates are paused while escalation is verified.' : 'Tạm khóa cập nhật trong khi xác minh chuyển cấp.'}
          </small>}
          {savingTicket && (
            <p role="status" className="enterprise-feedback">
              {t("Đang lưu thay đổi...")}
            </p>
          )}

          {saveSuccess && (
            <p role="status" className="enterprise-feedback is-success">
              {t(saveSuccess)}
            </p>
          )}

          {saveError && (
            <p role="alert" className="enterprise-feedback is-error">
              {t(saveError)}
            </p>
          )}

          {(dataSource !== 'api' || !ticket.backendId) && (
            <small>
              {t("Cần kết nối Backend để cập nhật trạng thái và mức ưu tiên.")}
            </small>
          )}
        </div>
      </section>
      <section className="panel ticket-checklist">
        <div className="enterprise-section-heading">
          <h2 className="enterprise-icon-title"><ClipboardCheck size={18} aria-hidden="true" /> {t("Thông tin cần xác minh")}</h2>
          <span className="enterprise-tag">{t("Đã xác minh")} {checkedFacts.length}/{missingFacts.length}</span>
        </div>

        <progress max={missingFacts.length} value={checkedFacts.length} aria-label={t("Tiến độ xác minh")} />
        <div className="missing-facts-grid">
          {missingFacts.map(fact => (
            <label className="missing-fact-item" key={fact}>
              <input
                type="checkbox"
                checked={checkedFacts.includes(fact)}
                onChange={() => toggleFact(fact)}
              />
              <span className="checklist-mark" aria-hidden="true"><Check size={12} strokeWidth={2.7} /></span>
              <span>{t(fact)}</span>
            </label>
          ))}
        </div>
      </section>
      <section className="panel ticket-suggestion">
        <h2 className="enterprise-icon-title"><Bot size={18} aria-hidden="true" /> {t("Đề xuất xử lý")}</h2>
        <p>{t("Kiểm tra thông tin yêu cầu và xác nhận tình trạng với khách hàng trước khi thực hiện.")}</p>
        <ol>
          <li>{t("Xem lại nội dung và lịch sử trao đổi.")}</li>
          <li>{t("Xác định nguyên nhân và mức độ ưu tiên.")}</li>
          <li>{t("Gửi phản hồi hướng dẫn cho khách hàng.")}</li>
        </ol>
        <button
          className="primary-button"
          aria-describedby={suggestionBlocked ? 'suggestion-hint' : undefined}
          disabled={suggestionBlocked}
          onClick={() => {
            if (suggestionBlocked) return
            setReply(`Chào bạn, mình đã tiếp nhận yêu cầu "${ticket.title}" và sẽ kiểm tra để hỗ trợ bạn. Bạn vui lòng cung cấp thêm thông tin về tình trạng đang gặp nhé.`)
          }}
        >
          <Sparkles size={16} aria-hidden="true" /> {t("Dùng gợi ý")}
        </button>
        {suggestionBlocked && <small className="ticket-action-hint" id="suggestion-hint">
          {english ? 'Suggestions are unavailable. Check the Copilot status and safety notices.' : 'Chưa thể dùng gợi ý. Xem trạng thái và cảnh báo an toàn trong phần Copilot.'}
        </small>}
        <small>{t("Gợi ý minh họa • Nhân viên cần kiểm tra trước khi gửi.")}</small>
      </section>
    </TicketRecordContext>
  </div>

  <div className="detail-footer">
    {deleteError && (
      <p role="alert" className="enterprise-feedback is-error">
        {t(deleteError)}
      </p>
    )}

    {canDelete && (
      confirmDelete ? (
        <div>
          <span>
            {t("Bạn có chắc chắn muốn xóa ticket này? Thao tác này không thể hoàn tác.")}
          </span>

          <button
            className="danger-button"
            disabled={deletingTicket || savingTicket}
            onClick={() => void handleDeleteTicket()}
          >
            {deletingTicket
              ? t('Đang xóa...')
              : t('Xác nhận xóa')}
          </button>

          <button
            className="secondary-button"
            disabled={deletingTicket}
            onClick={() => {
              setConfirmDelete(false)
              setDeleteError('')
            }}
          >
            {t("Hủy")}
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
          <Trash2 size={16} aria-hidden="true" /> {t("Xóa ticket")}
        </button>
      )
    )}
  </div>

</div>

}
