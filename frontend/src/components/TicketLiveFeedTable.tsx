import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import type { Ticket, TicketStatus } from '../types/ticket'
import { isEscalatedStatus, isResolvedStatus, ticketPriorityLabels, ticketStatusLabels } from '../types/ticket'
import { ArrowDown, ChevronLeft, ChevronRight, Search, RotateCcw, ShieldAlert, SlidersHorizontal } from 'lucide-react'

import WorkspaceState from './WorkspaceState'
import { TicketPriorityBadge, TicketStatusBadge } from './TicketBadge'
import { useTickets } from '../context/TicketsProvider'

const filterStatuses: TicketStatus[] = ['PENDING_REVIEW', 'PROCESSING', 'HAZARD_ESCALATED', 'RESOLVED', 'CLOSED']
const PAGE_SIZE = 7

export default function TicketLiveFeedTable({ tickets, loading, loadFailed, onSelect }: { tickets: Ticket[]; loading: boolean; loadFailed: boolean; onSelect: (ticket: Ticket) => void }) {
  const { demo, ticketOptions, optionsLoading, optionsError, reloadTicketOptions, getDeviceLabel } = useTickets()
  const [params, setParams] = useSearchParams()
  const keyword = params.get('search') ?? ''
  const statusParam = params.get('status')
  const status = statusParam && (filterStatuses.some(value => value === statusParam) || statusParam === 'SAFETY_ALERT')
    ? statusParam
    : 'ALL'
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
    setPriority('ALL')
    setDevice('ALL')
    setPage(1)

    setParams(current => {
      const next = new URLSearchParams(current)
      next.delete('search')
      next.delete('status')
      return next
    }, { replace: true })
  }
  return <>
    <section className="panel workspace-filter-panel" aria-labelledby="ticket-filters-title">
      <h2 id="ticket-filters-title" className="enterprise-icon-title"><SlidersHorizontal size={18} aria-hidden="true" /> Tìm kiếm và lọc</h2>
      <div className="workspace-filter-grid ticket-filter-grid">
      <label className="field-label">Tìm kiếm
        <span className="workspace-search"><Search size={18} aria-hidden="true" /><input aria-label="Tìm kiếm ticket" placeholder="Mã, tiêu đề hoặc khách hàng" value={keyword} onChange={event => {
        setPage(1)
        setParams(current => {
          const next = new URLSearchParams(current)
          if (event.target.value) next.set('search', event.target.value)
          else next.delete('search')
          return next
        }, { replace: true })
      }} /></span></label>
      <label className="field-label">Trạng thái
        <select aria-label="Lọc trạng thái" value={status} onChange={event => {
        const { value } = event.target
        setPage(1)
        setParams(current => {
          const next = new URLSearchParams(current)
          if (value === 'ALL') next.delete('status')
          else next.set('status', value)
          return next
        }, { replace: true })
      }}>
        <option value="ALL">Tất cả trạng thái</option>
        <optgroup label="Trạng thái xử lý">
          {filterStatuses.map(value => <option key={value} value={value}>{ticketStatusLabels[value]}</option>)}
        </optgroup>
        <optgroup label="Nhãn an toàn">
          <option value="SAFETY_ALERT">Có cảnh báo an toàn</option>
        </optgroup>
      </select></label>
      <label className="field-label">Ưu tiên
        <select aria-label="Lọc mức ưu tiên" value={priority} onChange={event => { setPriority(event.target.value); setPage(1) }}>
        <option value="ALL">Tất cả ưu tiên</option>
        {Object.entries(ticketPriorityLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select></label>
      <label className="field-label">Thiết bị
        <select aria-label="Lọc thiết bị" value={device} disabled={!devices.length} onChange={event => { setDevice(event.target.value); setPage(1) }}>
        <option value="ALL">{!demo && optionsLoading ? 'Đang tải thiết bị…' : 'Tất cả thiết bị'}</option>
        {devices.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></label>
          <button
            type="button"
            className="secondary-button"
            onClick={clearFilters}
            disabled={!hasActiveFilters}
          >
            <RotateCcw size={16} aria-hidden="true" />
            Xóa bộ lọc
          </button>
      </div>
    </section>

    <section className="ticket-feed enterprise-table-card workspace-data-card" aria-labelledby="ticket-feed-title">
      <div className="workspace-card-heading">
        <h2 id="ticket-feed-title">Yêu cầu hỗ trợ</h2>
        {!loading && !loadFailed && <span className="enterprise-tag">{filtered.length.toLocaleString('vi-VN')} ticket</span>}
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
              <th scope="col">Mã ticket</th>
              <th scope="col">Tiêu đề</th>
              <th scope="col">Thiết bị</th>
              <th scope="col">Trạng thái</th>
              <th scope="col">Ưu tiên</th>
              <th scope="col">Nhãn an toàn</th>
              <th scope="col">Người phụ trách</th>
              <th scope="col" aria-sort="descending"><span className="enterprise-inline">Ngày tiếp nhận <ArrowDown size={13} aria-hidden="true" /></span></th>
            </tr>
          </thead>

          <tbody>
            {loading
              ? Array.from({ length: 5 }, (_, index) => <tr key={index} aria-hidden="true">{Array.from({ length: 8 }, (_, cell) => <td key={cell}><span className="skeleton" /></td>)}</tr>)
              : filtered.slice(start, start + PAGE_SIZE).map(ticket => <tr key={ticket.id} className={ticket.safetyLabel ? 'ticket-row-danger' : undefined}>
                  <td><button className="ticket-id ticket-id-button" onClick={() => onSelect(ticket)}>{ticket.id}</button></td>
                  <td className="ticket-title">
                    <button className="ticket-open-link" onClick={() => onSelect(ticket)}>{ticket.title}</button>
                    <small className="crm22-customer">{ticket.customerName}</small>
                  </td>
                  <td>{getDeviceLabel(ticket)}</td>
                  <td><TicketStatusBadge status={ticket.status} /></td>
                  <td><TicketPriorityBadge priority={ticket.priority} /></td>

                  <td>{ticket.safetyLabel ? <span className="ticket-badge" data-tone="danger"><ShieldAlert size={14} aria-hidden="true" /> Có cảnh báo</span> : 'Không'}</td>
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
        <nav className="pagination" aria-label="Phân trang ticket"><button aria-label="Trang trước" disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}><ChevronLeft size={17} aria-hidden="true" /></button><span aria-current="page">Trang {currentPage} / {pageCount}</span><button aria-label="Trang sau" disabled={currentPage === pageCount} onClick={() => setPage(currentPage + 1)}><ChevronRight size={17} aria-hidden="true" /></button></nav>
      </div>
    </>}
    </section>
  </>
}
