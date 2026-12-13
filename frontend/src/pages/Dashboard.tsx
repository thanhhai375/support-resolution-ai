import { BookOpen, Clock3, Database, Layers3, List, PieChart, ShieldAlert, ThumbsUp, Ticket } from 'lucide-react'
import { Link } from 'react-router-dom'
import loginHeroBg from '../assets/songnhat/login-hero-bg.jpg'
import DashboardPriorityQueue from '../components/DashboardPriorityQueue'
import StatCard from '../components/StatCard'
import TicketTrend from '../components/TicketTrend'
import { formatKpiRate, useDashboardKpis } from '../context/DashboardKpisProvider'
import { useDashboardSummary } from '../context/DashboardSummaryProvider'
import { useTickets } from '../context/TicketsProvider'
import { isResolvedStatus } from '../types/ticket'

const numberFormat = new Intl.NumberFormat('vi-VN')
const noData = 'Chưa có dữ liệu'

export default function Dashboard() {
  const { tickets, loading, ticketLoadFailed, dataSource } = useTickets()
  const kpis = useDashboardKpis()
  const summary = useDashboardSummary()
  const hasTicketData = !loading && !ticketLoadFailed && dataSource === 'api'
  const openTickets = hasTicketData ? tickets.filter(ticket => !isResolvedStatus(ticket.status)) : null
  const pending = openTickets?.filter(ticket => ticket.status === 'PENDING_REVIEW').length
  const count = (value?: number) => value === undefined ? '—' : numberFormat.format(value)

  return (
    <div className="enterprise-page enterprise-dashboard corporate-dashboard">
      <header className="dashboard-overview">
        <div className="dashboard-hero-copy">
          <p className="dashboard-context">SONG NHẬT · SUPPORT RESOLUTION COPILOT</p>
          <h1>Chào mừng đến với Song Nhật</h1>
          <p className="subtitle">Hệ thống hỗ trợ và thẩm định kỹ thuật nội bộ</p>
          <div className="dashboard-actions">
            <Link className="primary-button" to="/tickets?status=PENDING_REVIEW"><Layers3 size={18} aria-hidden="true" /> Mở hàng đợi chờ duyệt</Link>
            <Link className="secondary-button" to="/tickets"><List size={18} aria-hidden="true" /> Danh sách ticket</Link>
          </div>
        </div>
        <div className="dashboard-hero-media">
          <img src={loginHeroBg} alt="Trụ sở Công ty TNHH TMDV Song Nhật" />
        </div>
      </header>

      <section className="stats-grid dashboard-stats" aria-label="Chỉ số tổng quan" aria-busy={loading || kpis.loading}>
        <StatCard label="Tổng ticket đang mở" value={count(openTickets?.length)} loading={loading} helper={hasTicketData ? 'Ticket chưa hoàn tất' : noData} icon={Ticket} tone="blue" />
        <StatCard label="Chờ duyệt & thẩm định" value={count(pending)} loading={loading} helper="Sắp hết hạn trong 1 ngày · chưa có dữ liệu" icon={Clock3} tone="orange" />
        <StatCard label="Cảnh báo an toàn / HOLD" value="—" helper={openTickets ? `Nguy hiểm: ${count(openTickets.filter(ticket => ticket.safetyLabel).length)} · HOLD: chưa có dữ liệu` : noData} icon={ShieldAlert} tone="red" />
        <StatCard label="Tỷ lệ hỗ trợ hữu ích" value={kpis.usefulRate === null ? '—' : formatKpiRate(kpis.usefulRate)} loading={kpis.loading} helper={`Mục tiêu ≥ 80% · ${kpis.usefulHelper}`} icon={ThumbsUp} tone="green" />
      </section>

      <div className="dashboard-panels">
        <DashboardPriorityQueue tickets={openTickets} loading={loading} />
        <section className="panel dashboard-outcomes" aria-labelledby="dashboard-outcomes-title">
          <h2 id="dashboard-outcomes-title" className="enterprise-icon-title"><PieChart size={21} aria-hidden="true" /> Phân tách kết quả xử lý (REV 05)</h2>
          <div className="dashboard-outcome-content">
            <div className="dashboard-outcome-ring" aria-hidden="true">—</div>
            <dl className="dashboard-details">
              <div><dt>Đóng hành chính</dt><dd>—</dd></div>
              <div><dt>Khách hàng xác nhận</dt><dd>—</dd></div>
            </dl>
          </div>
          <p className="subtitle">Chưa có dữ liệu tổng hợp REV 05.</p>
        </section>
      </div>

      <div className="dashboard-operations">
        <TicketTrend title="Xu hướng tiếp nhận 8 ngày" loading={loading} unavailable={!hasTicketData && !loading} dashboard />
        <section className="panel" aria-labelledby="dashboard-batch-title">
          <h2 id="dashboard-batch-title" className="enterprise-icon-title"><BookOpen size={21} aria-hidden="true" /> Batch &amp; Tri thức</h2>
          <dl className="dashboard-details">
            <div><dt>Tri thức (đoạn)</dt><dd>— / 300</dd></div>
            <div><dt>Quarantine</dt><dd>—</dd></div>
            <div><dt>Batch gần nhất</dt><dd>{summary.batchLabel}</dd></div>
          </dl>
          {summary.status === 'unavailable' && <p className="subtitle">Chưa có nguồn dữ liệu tổng hợp.</p>}
          {summary.status === 'error' && <button type="button" className="secondary-button" onClick={summary.retry}>Thử tải lại</button>}
        </section>
        <section className="panel" aria-labelledby="dashboard-quota-title">
          <h2 id="dashboard-quota-title" className="enterprise-icon-title"><Database size={21} aria-hidden="true" /> Hạn mức tháng</h2>
          <dl className="dashboard-details">
            <div><dt>Gói Copilot</dt><dd>— / 800</dd></div>
            <div><dt>Lượt gọi AI</dt><dd>— / 1.600</dd></div>
            <div><dt>Độ trễ P95</dt><dd>—</dd></div>
          </dl>
          <p className="subtitle">{noData}</p>
        </section>
      </div>
    </div>
  )
}
