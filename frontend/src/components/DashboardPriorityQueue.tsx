import { useSettings, useTranslate } from '../preferences/settings'
import { useState } from 'react'
import { List, ShieldAlert } from 'lucide-react'
import { Link } from 'react-router-dom'
import { TicketPriorityBadge, TicketStatusBadge } from './TicketBadge'
import type { PriorityQueueItem } from '../services/dashboardSummaryService'

const pageSize = 5
const filters = [
  { id: 'all', label: 'Tất cả' },
  { id: 'HAZARD_ESCALATED', label: 'Nguy hiểm' },
  { id: 'PENDING_REVIEW', label: 'Chờ duyệt' },
  { id: 'HOLD', label: 'HOLD' },
] as const

function QueuePriority({ value }: { value: string }) {
  const priority = value === 'CRITICAL' ? 'URGENT' : value
  if (priority === 'URGENT' || priority === 'HIGH' || priority === 'MEDIUM' || priority === 'LOW') {
    return <TicketPriorityBadge priority={priority} />
  }
  return <>{value || '—'}</>
}

export default function DashboardPriorityQueue({ tickets, loading }: { tickets: PriorityQueueItem[] | null; loading: boolean }) {
  const t = useTranslate()
  const english = useSettings().language === 'en'
  const dateFormat = new Intl.DateTimeFormat(english ? 'en-GB' : 'vi-VN', { dateStyle: 'short', timeStyle: 'short' })
  const [filter, setFilter] = useState<(typeof filters)[number]['id']>('all')
  const [page, setPage] = useState(1)
  const filtered = (tickets ?? []).filter(ticket => filter === 'all' || ticket.control_status === filter)
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize))
  const currentPage = Math.min(page, pageCount)
  const start = (currentPage - 1) * pageSize
  const rows = filtered.slice(start, start + pageSize)

  function selectFilter(id: typeof filter) {
    if (id === filter) return
    setFilter(id)
    setPage(1)
  }

  let message = 'Không có ticket phù hợp.'
  if (loading) message = 'Đang tải hàng đợi…'
  else if (!tickets) message = 'Chưa tải được dữ liệu hàng đợi từ máy chủ.'

  return (
    <section className="panel dashboard-queue" aria-labelledby="dashboard-queue-title" aria-busy={loading}>
      <h2 id="dashboard-queue-title" className="enterprise-icon-title"><List size={22} aria-hidden="true" /> {t("Hàng đợi cần xử lý ưu tiên")}</h2>
      <div className="dashboard-filters" role="group" aria-label={t("Lọc hàng đợi ưu tiên")}>
        {filters.map(({ id, label }) => <button key={id} type="button" aria-pressed={filter === id} onClick={() => selectFilter(id)}>{t(label)}</button>)}
      </div>
      <div className="table-scroll dashboard-queue-table" role="region" aria-label={t("Bảng hàng đợi ưu tiên")} tabIndex={rows.length ? 0 : undefined}>
        <table>
          <thead><tr>
            <th scope="col">{t("Mã ticket")}</th><th scope="col">{t("Tiêu đề")}</th><th scope="col">{t("Nhãn an toàn")}</th>
            <th scope="col">{t("Trạng thái")}</th><th scope="col">{t("Ưu tiên")}</th><th scope="col">{english ? 'Approval expiry' : 'Hạn duyệt'}</th>
          </tr></thead>
          <tbody>
            {rows.map(ticket => <tr key={ticket.ticket_id}>
              <td><Link className="ticket-id" to={`/tickets/${encodeURIComponent(ticket.ticket_number)}`}>{ticket.ticket_number}</Link></td>
              <td className="ticket-title">{ticket.subject}</td>
              <td>{ticket.control_status === 'HAZARD_ESCALATED' ? <span className="ticket-badge" data-tone="danger"><ShieldAlert size={13} aria-hidden="true" /> {t("Nguy hiểm")}</span> : '—'}</td>
              <td>{ticket.control_status === 'HOLD' || ticket.control_status === 'EXPIRING_SOON'
                ? <span className="ticket-badge" data-tone="pending">{ticket.control_status === 'HOLD' ? 'HOLD' : english ? 'Expiring soon' : 'Sắp hết hạn'}</span>
                : <TicketStatusBadge status={ticket.control_status} />}</td>
              <td><QueuePriority value={ticket.priority} /></td>
              <td>{ticket.approval_expires_at
                ? <time dateTime={ticket.approval_expires_at}>{dateFormat.format(new Date(ticket.approval_expires_at))}</time>
                : '—'}</td>
            </tr>)}
            {!rows.length && <tr><td className="dashboard-queue-state" colSpan={6}><span role="status">{t(message)}</span></td></tr>}
          </tbody>
        </table>
      </div>
      {!loading && tickets && (
        <nav className="dashboard-filters" aria-label={t('Phân trang ticket')}>
          <button type="button" disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}>
            {t('Trang trước')}
          </button>
          <span className="subtitle" aria-live="polite">
            {english ? 'Page' : 'Trang'} {currentPage}/{pageCount} · {t('Tổng số ticket')} {filtered.length}
          </span>
          <button type="button" disabled={currentPage === pageCount} onClick={() => setPage(currentPage + 1)}>
            {t('Trang sau')}
          </button>
        </nav>
      )}
    </section>
  )
}
