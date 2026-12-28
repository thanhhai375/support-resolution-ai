import { productLabel, useSettings, useTranslate } from '../preferences/settings'
import { useMemo, useState, type SyntheticEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import type { Ticket, TicketStatus } from '../types/ticket'
import { isEscalatedStatus, ticketPriorityLabels, ticketStatusLabels } from '../types/ticket'
import { ArrowDown, ChevronLeft, ChevronRight, Search, RotateCcw, ShieldAlert, SlidersHorizontal } from 'lucide-react'

import WorkspaceState from './WorkspaceState'
import { TicketPriorityBadge, TicketStatusBadge } from './TicketBadge'
import { useTickets } from '../context/TicketsProvider'

const filterStatuses: TicketStatus[] = ['OPEN', 'PENDING_REVIEW', 'PROCESSING', 'HAZARD_ESCALATED', 'RESOLVED', 'CLOSED']
const pageSizes = [7, 15, 25]

function updateTitleTooltip({ currentTarget }: SyntheticEvent<HTMLButtonElement>) {
  const text = currentTarget.querySelector('span')
  if (text && text.scrollHeight > text.clientHeight) currentTarget.title = text.textContent ?? ''
  else currentTarget.removeAttribute('title')
}

export default function TicketLiveFeedTable({ tickets, loading, loadFailed, onSelect }: { tickets: Ticket[]; loading: boolean; loadFailed: boolean; onSelect: (ticket: Ticket) => void }) {
  const t = useTranslate()
  const english = useSettings().language === 'en'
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
  const [pageSize, setPageSize] = useState(pageSizes[0])

  const filtered = useMemo(() => tickets.filter(ticket => {
    const text = `${ticket.id} ${ticket.title} ${ticket.customerName} ${ticket.device} ${productLabel(ticket.device, t)}`.toLocaleLowerCase('vi')
    const matchesStatus = status === 'ALL' || ticket.status === status
      || (status === 'HAZARD_ESCALATED' && isEscalatedStatus(ticket.status))
      || (status === 'SAFETY_ALERT' && ticket.safetyLabel)
    return text.includes(keyword.trim().toLocaleLowerCase('vi'))
      && matchesStatus
      && (priority === 'ALL' || ticket.priority === priority)
      && (device === 'ALL' || (demo ? ticket.device : ticket.productId) === device)
  }), [tickets, keyword, status, priority, device, demo, t])

  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize))
  const currentPage = Math.min(page, pageCount)
  const start = (currentPage - 1) * pageSize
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
      <h2 id="ticket-filters-title" className="enterprise-icon-title"><SlidersHorizontal size={18} aria-hidden="true" /> {t("Tìm kiếm và lọc")}</h2>
      <div className="workspace-filter-grid ticket-filter-grid">
      <label className="field-label">{t("Tìm kiếm")}
        <span className="workspace-search"><Search size={18} aria-hidden="true" /><input aria-label={t("Tìm kiếm ticket")} placeholder={t("Mã, tiêu đề hoặc khách hàng")} value={keyword} onChange={event => {
        setPage(1)
        setParams(current => {
          const next = new URLSearchParams(current)
          if (event.target.value) next.set('search', event.target.value)
          else next.delete('search')
          return next
        }, { replace: true })
      }} /></span></label>
      <label className="field-label">{t("Trạng thái")}
        <select aria-label={t("Lọc trạng thái")} value={status} onChange={event => {
        const { value } = event.target
        setPage(1)
        setParams(current => {
          const next = new URLSearchParams(current)
          if (value === 'ALL') next.delete('status')
          else next.set('status', value)
          return next
        }, { replace: true })
      }}>
        <option value="ALL">{t("Tất cả trạng thái")}</option>
        <optgroup label={t("Trạng thái xử lý")}>
          {filterStatuses.map(value => <option key={value} value={value}>{t(ticketStatusLabels[value])}</option>)}
        </optgroup>
        <optgroup label={t("Nhãn an toàn")}>
          <option value="SAFETY_ALERT">{t("Có cảnh báo an toàn")}</option>
        </optgroup>
      </select></label>
      <label className="field-label">{t("Ưu tiên")}
        <select aria-label={t("Lọc mức ưu tiên")} value={priority} onChange={event => { setPriority(event.target.value); setPage(1) }}>
        <option value="ALL">{t("Tất cả ưu tiên")}</option>
        {Object.entries(ticketPriorityLabels).map(([key, label]) => <option key={key} value={key}>{t(label)}</option>)}
      </select></label>
      <label className="field-label">{t("Thiết bị")}
        <select aria-label={t("Lọc thiết bị")} value={device} disabled={!devices.length} onChange={event => { setDevice(event.target.value); setPage(1) }}>
        <option value="ALL">{!demo && optionsLoading ? t('Đang tải thiết bị…') : t('Tất cả thiết bị')}</option>
        {devices.map(item => <option key={item.id} value={item.id}>{productLabel(item.name, t)}</option>)}
      </select></label>
          <button
            type="button"
            className="secondary-button"
            onClick={clearFilters}
            disabled={!hasActiveFilters}
          >
            <RotateCcw size={16} aria-hidden="true" />
            {t("Xóa bộ lọc")}
          </button>
      </div>
    </section>

    <section className="ticket-feed enterprise-table-card workspace-data-card" aria-labelledby="ticket-feed-title">
      <div className="workspace-card-heading">
        <h2 id="ticket-feed-title">{t("Yêu cầu hỗ trợ")}</h2>
        {!loading && !loadFailed && <span className="enterprise-tag">{filtered.length.toLocaleString('vi-VN')} ticket</span>}
      </div>
    {!demo && optionsError && !loadFailed && (
      <WorkspaceState status="error" title={t("Không tải được danh sách thiết bị")} compact>
        <button type="button" className="secondary-button" onClick={reloadTicketOptions}>{t("Thử lại")}</button>
      </WorkspaceState>
    )}
    {loading && <div className="sr-only" role="status">{t("Đang tải danh sách ticket…")}</div>}
    {!loading && loadFailed && (
      <WorkspaceState status="error" title={t("Không tải được danh sách ticket")} description={t("Tải lại trang để thử kết nối với API ticket.")} />
    )}
    {!loading && !loadFailed && filtered.length === 0 && (
      <WorkspaceState
        title={hasActiveFilters ? t('Không tìm thấy ticket phù hợp') : t('Chưa có ticket')}
        description={hasActiveFilters ? t('Thử từ khóa khác hoặc xóa bộ lọc.') : t('Nguồn dữ liệu hiện tại chưa có yêu cầu hỗ trợ.')}
      >
        {hasActiveFilters && <button className="secondary-button" onClick={clearFilters}>{t("Hiện tất cả ticket")}</button>}
      </WorkspaceState>
    )}

    {(loading || (!loadFailed && filtered.length > 0)) && <>
      <p className="enterprise-table-hint">{t("Cuộn ngang để xem tất cả cột.")}</p>
      <div className="table-scroll" key={`${currentPage}-${pageSize}`} role="region" aria-label={t("Bảng ticket")} tabIndex={0}>
        <table className="crm22-ticket-table">
          <thead>
            <tr>
              <th scope="col">{t("Mã ticket")}</th>
              <th scope="col">{t("Tiêu đề")}</th>
              <th scope="col">{t("Thiết bị")}</th>
              <th scope="col">{t("Trạng thái")}</th>
              <th scope="col">{t("Ưu tiên")}</th>
              <th scope="col">{t("Nhãn an toàn")}</th>
              <th scope="col">{t("Người phụ trách")}</th>
              <th scope="col" aria-sort="descending"><span className="enterprise-inline">{t("Ngày tiếp nhận")} <ArrowDown size={13} aria-hidden="true" /></span></th>
            </tr>
          </thead>

          <tbody>
            {loading
              ? Array.from({ length: 5 }, (_, index) => <tr key={index} aria-hidden="true">{Array.from({ length: 8 }, (_, cell) => <td key={cell}><span className="skeleton" /></td>)}</tr>)
              : filtered.slice(start, start + pageSize).map(ticket => <tr key={ticket.id} className={ticket.safetyLabel ? 'ticket-row-danger' : undefined}>
                  <td><button className="ticket-id ticket-id-button" onClick={() => onSelect(ticket)}>{ticket.id}</button></td>
                  <td className="ticket-title">
                    <button className="ticket-open-link" onClick={() => onSelect(ticket)}
                      onMouseEnter={updateTitleTooltip} onFocus={updateTitleTooltip}>
                      <span>{ticket.title}</span>
                    </button>
                    <small className="crm22-customer">{ticket.customerName}</small>
                  </td>
                  <td>{productLabel(getDeviceLabel(ticket), t)}</td>
                  <td><TicketStatusBadge status={ticket.status} /></td>
                  <td><TicketPriorityBadge priority={ticket.priority} /></td>

                  <td>{ticket.safetyLabel ? <span className="ticket-badge" data-tone="danger"><ShieldAlert size={14} aria-hidden="true" /> {t("Có cảnh báo")}</span> : t('Không')}</td>
                  <td>
                    {ticket.assignee || t('Chưa phân công')}
                  </td>

                  <td title={ticket.createdAt ? new Date(ticket.createdAt).toLocaleString('vi-VN') : undefined}>
                    {ticket.createdAt
                      ? new Date(ticket.createdAt).toLocaleDateString('vi-VN')
                      : t('Chưa có')}
                  </td>
                </tr>)}
          </tbody>
        </table>
      </div>

      <div className="table-footer">
        <span aria-live="polite">{loading ? t('Đang tải…') : <>{t("Hiển thị")} {filtered.length ? start + 1 : 0}–{Math.min(start + pageSize, filtered.length)} {t("trên")} {filtered.length} ticket</>}</span>
        <label className="ticket-page-size">
          {english ? 'Rows per page' : 'Số dòng mỗi trang'}
          <select value={pageSize} disabled={loading} onChange={event => {
            setPageSize(Number(event.target.value))
            setPage(1)
          }}>
            {pageSizes.map(size => <option key={size} value={size}>{size}</option>)}
          </select>
        </label>
        <nav className="pagination" aria-label={t("Phân trang ticket")}><button aria-label={t("Trang trước")} disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}><ChevronLeft size={17} aria-hidden="true" /></button><span aria-current="page">{t("Trang")} {currentPage} / {pageCount}</span><button aria-label={t("Trang sau")} disabled={currentPage === pageCount} onClick={() => setPage(currentPage + 1)}><ChevronRight size={17} aria-hidden="true" /></button></nav>
      </div>
    </>}
    </section>
  </>
}
