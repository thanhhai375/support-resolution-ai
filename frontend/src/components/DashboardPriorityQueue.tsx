import { useMemo, useState } from 'react'
import { List, ShieldAlert } from 'lucide-react'
import { Link } from 'react-router-dom'
import { TicketPriorityBadge, TicketStatusBadge } from './TicketBadge'
import type { Ticket } from '../types/ticket'

const filters = [
  { id: 'all', label: 'Tất cả' },
  { id: 'danger', label: 'Nguy hiểm' },
  { id: 'pending', label: 'Chờ duyệt' },
  { id: 'hold', label: 'HOLD' },
] as const

const priorityRank = { URGENT: 4, HIGH: 3, MEDIUM: 2, LOW: 1 }
const formatNumber = new Intl.NumberFormat('vi-VN')

function receivedTime(value: string) {
  const time = Date.parse(value)
  return Number.isFinite(time) ? time : Infinity
}

function formatWaitingTime(createdAt: string, now: number) {
  const minutes = Math.floor((now - receivedTime(createdAt)) / 60000)
  if (minutes < 0) return '—'
  if (minutes < 60) return `${formatNumber.format(minutes)} phút`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${formatNumber.format(hours)} giờ`
  const days = formatNumber.format(Math.floor(hours / 24))
  const remainingHours = hours % 24
  return remainingHours ? `${days} ngày ${remainingHours} giờ` : `${days} ngày`
}

export default function DashboardPriorityQueue({ tickets, loading }: { tickets: Ticket[] | null; loading: boolean }) {
  const [filter, setFilter] = useState<(typeof filters)[number]['id']>('all')
  const rows = useMemo(() => {
    if (!tickets || filter === 'hold') return []
    return tickets.filter(ticket => {
      if (filter === 'danger') return ticket.safetyLabel
      if (filter === 'pending') return ticket.status === 'PENDING_REVIEW'
      return true
    }).sort((first, second) =>
      Number(second.safetyLabel) - Number(first.safetyLabel)
      || Number(second.status === 'PENDING_REVIEW') - Number(first.status === 'PENDING_REVIEW')
      || priorityRank[second.priority] - priorityRank[first.priority]
      || receivedTime(first.createdAt) - receivedTime(second.createdAt)
      || first.id.localeCompare(second.id)
    ).slice(0, 5)
  }, [filter, tickets])
  const now = Date.now()

  let message = 'Không có ticket phù hợp.'
  if (loading) message = 'Đang tải hàng đợi…'
  else if (filter === 'hold') message = 'Chưa có dữ liệu HOLD cho hàng đợi.'
  else if (!tickets) message = 'Chưa tải được dữ liệu hàng đợi từ máy chủ.'

  return (
    <section className="panel dashboard-queue" aria-labelledby="dashboard-queue-title" aria-busy={loading}>
      <h2 id="dashboard-queue-title" className="enterprise-icon-title"><List size={22} aria-hidden="true" /> Hàng đợi cần xử lý ưu tiên</h2>
      <div className="dashboard-filters" role="group" aria-label="Lọc hàng đợi ưu tiên">
        {filters.map(({ id, label }) => <button key={id} type="button" aria-pressed={filter === id} onClick={() => setFilter(id)}>{label}</button>)}
      </div>
      <div className="table-scroll dashboard-queue-table" role="region" aria-label="Bảng hàng đợi ưu tiên" tabIndex={rows.length ? 0 : undefined}>
        <table>
          <thead><tr>
            <th scope="col">Mã ticket</th><th scope="col">Tiêu đề</th><th scope="col">Nhãn an toàn</th>
            <th scope="col">Trạng thái</th><th scope="col">Ưu tiên</th><th scope="col">Thời gian chờ</th>
          </tr></thead>
          <tbody>
            {rows.map(ticket => <tr key={ticket.backendId ?? ticket.id}>
              <td><Link className="ticket-id" to={`/tickets/${encodeURIComponent(ticket.id)}`}>{ticket.id}</Link></td>
              <td className="ticket-title">{ticket.title}</td>
              <td>{ticket.safetyLabel ? <span className="ticket-badge" data-tone="danger"><ShieldAlert size={13} aria-hidden="true" /> Nguy hiểm</span> : '—'}</td>
              <td><TicketStatusBadge status={ticket.status} /></td>
              <td><TicketPriorityBadge priority={ticket.priority} /></td>
              <td>{formatWaitingTime(ticket.createdAt, now)}</td>
            </tr>)}
            {!rows.length && <tr><td className="dashboard-queue-state" colSpan={6}><span role="status">{message}</span></td></tr>}
          </tbody>
        </table>
      </div>
    </section>
  )
}
