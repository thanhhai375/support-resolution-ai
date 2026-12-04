import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import type { Ticket, TicketPriority, TicketStatus } from '../types/ticket'
import { isEscalatedStatus, isResolvedStatus } from '../types/ticket'
import { ArrowDown, ArrowUpRight, ChevronLeft, ChevronRight, Search, RotateCcw, ShieldAlert, ShieldCheck } from 'lucide-react'

import WorkspaceState from './WorkspaceState'
import { useTickets } from '../context/TicketsProvider'

const statusLabels: Record<TicketStatus, string> = {
  PENDING_REVIEW: 'Chờ duyệt',
  PROCESSING: 'Đang xử lý',
  HAZARD_ESCALATED: 'Đã chuyển cấp',
  RESOLVED: 'Đã giải quyết',
  AI_SOLVED: 'Đã giải quyết',
  ESCALATED: 'Đã chuyển cấp',
  CLOSED: 'Đã đóng',
}
const priorityLabels: Record<TicketPriority, string> = { LOW: 'Thấp', MEDIUM: 'Trung bình', HIGH: 'Cao', URGENT: 'Khẩn cấp' }
const PAGE_SIZE = 7

function getStatusLabel(status: TicketStatus) {
  return statusLabels[status]
}
function getStatusClass(status: TicketStatus) {
  if (isResolvedStatus(status)) return 'resolved'
  if (isEscalatedStatus(status)) return 'hazard'
  if (status === 'CLOSED') return 'closed'
  return status === 'PENDING_REVIEW' ? 'pending' : 'processing'
}

export default function TicketLiveFeedTable({ tickets, loading, loadFailed, onSelect }: { tickets: Ticket[]; loading: boolean; loadFailed: boolean; onSelect: (ticket: Ticket) => void }) {
  const { demo, ticketOptions, optionsLoading, optionsError, reloadTicketOptions, getDeviceLabel } = useTickets()
  const [params, setParams] = useSearchParams()
  const keyword = params.get('search') ?? ''
  const [status, setStatus] = useState('ALL')
  const [priority, setPriority] = useState('ALL')
  const [device, setDevice] = useState('ALL')
  const [page, setPage] = useState(1)

  const filtered = useMemo(() => tickets.filter(ticket => {
    const text = `${ticket.id} ${ticket.title} ${ticket.customerName} ${ticket.device}`.toLocaleLowerCase('vi')
    const matchesStatus = status === 'ALL' || ticket.status === status
      || (status === 'RESOLVED' && isResolvedStatus(ticket.status))
      || (status === 'HAZARD_ESCALATED' && isEscalatedStatus(ticket.status))
      || (status === 'SAFETY_ALERT' && ticket.safetyLabel)
    return text.includes(keyword.trim().toLocaleLowerCase('vi'))
      && matchesStatus
      && (priority === 'ALL' || ticket.priority === priority)
      && (device === 'ALL' || (demo ? ticket.device : ticket.productId) === device)
  }), [tickets, keyword, status, priority, device, demo])

  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const currentPage = Math.min(page, pageCount)
  const start = (currentPage - 1) * PAGE_SIZE
  const devices = demo
    ? [...new Set(tickets.map(ticket => ticket.device).filter(Boolean))].map(name => ({ id: name, name }))
    : ticketOptions?.products ?? []
  const hasActiveFilters =
    keyword.trim() !== '' ||
    status !== 'ALL' ||
    priority !== 'ALL' ||
    device !== 'ALL'

  function clearFilters() {
    setStatus('ALL')
    setPriority('ALL')
    setDevice('ALL')
    setPage(1)

    setParams(current => {
      const next = new URLSearchParams(current)
      next.delete('search')
      return next
    }, { replace: true })
  }
  return <section className="ticket-feed enterprise-table-card" aria-labelledby="ticket-feed-title">
    <div className="enterprise-section-heading enterprise-table-heading">
      <h2 id="ticket-feed-title">Yêu cầu hỗ trợ</h2>
      {!loading && !loadFailed && <span className="enterprise-tag">{tickets.length.toLocaleString('vi-VN')} ticket</span>}
    </div>
    <div className="table-toolbar">
      <label className="search-box"><Search size={19} strokeWidth={2.2} aria-hidden="true" /><input aria-label="Tìm kiếm ticket" placeholder="Tìm mã, tiêu đề hoặc khách hàng…" value={keyword} onChange={event => {
        setPage(1)
        setParams(current => {
          const next = new URLSearchParams(current)
          if (event.target.value) next.set('search', event.target.value)
          else next.delete('search')
          return next
        }, { replace: true })
      }} /></label>
      <select aria-label="Lọc trạng thái" value={status} onChange={event => { setStatus(event.target.value); setPage(1) }}>
        <option value="ALL">Tất cả trạng thái</option>
        <optgroup label="Trạng thái xử lý">
          <option value="PENDING_REVIEW">Chờ duyệt</option>
          <option value="PROCESSING">Đang xử lý</option>
          <option value="HAZARD_ESCALATED">Đã chuyển cấp</option>
          <option value="RESOLVED">Đã giải quyết</option>
          <option value="CLOSED">Đã đóng</option>
        </optgroup>
        <optgroup label="Nhãn an toàn">
          <option value="SAFETY_ALERT">Có cảnh báo an toàn</option>
        </optgroup>
      </select>
      <select aria-label="Lọc mức ưu tiên" value={priority} onChange={event => { setPriority(event.target.value); setPage(1) }}>
        <option value="ALL">Tất cả mức ưu tiên</option>
        {Object.entries(priorityLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select>
      <select aria-label="Lọc thiết bị" value={device} disabled={!devices.length} onChange={event => { setDevice(event.target.value); setPage(1) }}>
        <option value="ALL">{!demo && optionsLoading ? 'Đang tải thiết bị…' : 'Tất cả thiết bị'}</option>
        {devices.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
        {hasActiveFilters && (
          <button
            type="button"
            className="ticket-clear-filters"
            onClick={clearFilters}
          >
            <RotateCcw size={16} aria-hidden="true" />
            Xóa bộ lọc
          </button>
        )}
    </div>

    {!demo && optionsError && !loadFailed && (
      <WorkspaceState status="error" title="Không tải được danh sách thiết bị" compact>
        <button type="button" className="secondary-button" onClick={reloadTicketOptions}>Thử lại</button>
      </WorkspaceState>
    )}
    {loading && <div className="sr-only" role="status">Đang tải danh sách ticket…</div>}
    {!loading && loadFailed && (
      <WorkspaceState status="error" title="Không tải được danh sách ticket" description="Tải lại trang để thử kết nối với API ticket." />
    )}
    {!loading && !loadFailed && filtered.length === 0 && (
      <WorkspaceState
        title={hasActiveFilters ? 'Không tìm thấy ticket phù hợp' : 'Chưa có ticket'}
        description={hasActiveFilters ? 'Thử từ khóa khác hoặc xóa bộ lọc.' : 'Nguồn dữ liệu hiện tại chưa có yêu cầu hỗ trợ.'}
      >
        {hasActiveFilters && <button className="secondary-button" onClick={clearFilters}>Hiện tất cả ticket</button>}
      </WorkspaceState>
    )}

    {(loading || (!loadFailed && filtered.length > 0)) && <>
      <p className="enterprise-table-hint">Cuộn ngang để xem tất cả cột.</p>
      <div className="table-scroll" role="region" aria-label="Bảng ticket" tabIndex={0}>
        <table className="crm22-ticket-table">
          <thead>
            <tr>
              <th scope="col">Ticket</th>
              <th scope="col">Trạng thái</th>
              <th scope="col">Ưu tiên</th>
              <th scope="col">Thiết bị</th>
              <th scope="col">Nhãn an toàn</th>
              <th scope="col">Người phụ trách</th>
              <th scope="col" aria-sort="descending"><span className="enterprise-inline">Ngày tiếp nhận <ArrowDown size={13} aria-hidden="true" /></span></th>
            </tr>
          </thead>

          <tbody>
            {loading
              ? Array.from({ length: 5 }, (_, index) => <tr key={index} aria-hidden="true">{Array.from({ length: 7 }, (_, cell) => <td key={cell}><span className="skeleton" /></td>)}</tr>)
              : filtered.slice(start, start + PAGE_SIZE).map(ticket => <tr key={ticket.id}>
                  <td className="ticket-title">
                    <button className="ticket-open-link" onClick={() => onSelect(ticket)}>{ticket.title}<ArrowUpRight size={13} aria-hidden="true" /></button>
                    <div className="ticket-row-meta">
                      <button className="ticket-id ticket-id-button" onClick={() => onSelect(ticket)}>{ticket.id}</button>
                      <small className="crm22-customer">{ticket.customerName}</small>
                    </div>
                  </td>
                  <td><span className={`status status-${getStatusClass(ticket.status)}`}>{getStatusLabel(ticket.status)}</span></td>
                  <td>
                    <span className={`priority priority-${ticket.priority.toLowerCase()}`}>
                      {priorityLabels[ticket.priority]}
                    </span>
                  </td>

                  <td>{getDeviceLabel(ticket)}</td>
                  <td>{ticket.safetyLabel ? <span className="crm22-safety yes" title="Ticket có nhãn cảnh báo an toàn"><ShieldAlert size={14} aria-hidden="true" /> Có cảnh báo</span> : <span className="crm22-safety no" title="Ticket không có nhãn cảnh báo an toàn"><ShieldCheck size={14} aria-hidden="true" /> Không</span>}</td>
                  <td>
                    {ticket.assignee || 'Chưa phân công'}
                  </td>

                  <td title={ticket.createdAt ? new Date(ticket.createdAt).toLocaleString('vi-VN') : undefined}>
                    {ticket.createdAt
                      ? new Date(ticket.createdAt).toLocaleDateString('vi-VN')
                      : 'Chưa có'}
                  </td>
                </tr>)}
          </tbody>
        </table>
      </div>

      <div className="table-footer">
        <span aria-live="polite">{loading ? 'Đang tải…' : <>Hiển thị {filtered.length ? start + 1 : 0}–{Math.min(start + PAGE_SIZE, filtered.length)} trên {filtered.length} ticket</>}</span>
        <div className="pagination"><button aria-label="Trang trước" disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}><ChevronLeft size={17} aria-hidden="true" /></button><span>Trang {currentPage} / {pageCount}</span><button aria-label="Trang sau" disabled={currentPage === pageCount} onClick={() => setPage(currentPage + 1)}><ChevronRight size={17} aria-hidden="true" /></button></div>
      </div>
    </>}
  </section>
}
