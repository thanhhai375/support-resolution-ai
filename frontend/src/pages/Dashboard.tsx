import { useTranslate } from '../preferences/settings'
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
  const t = useTranslate()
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
          <h1>{t("Chào mừng đến với Song Nhật")}</h1>
          <p className="subtitle">{t("Hệ thống hỗ trợ và thẩm định kỹ thuật nội bộ")}</p>
          <div className="dashboard-actions">
            <Link className="primary-button" to="/tickets?status=PENDING_REVIEW"><Layers3 size={18} aria-hidden="true" /> {t("Mở hàng đợi chờ duyệt")}</Link>
            <Link className="secondary-button" to="/tickets"><List size={18} aria-hidden="true" /> {t("Danh sách ticket")}</Link>
          </div>
        </div>
        <div className="dashboard-hero-media">
          <img src={loginHeroBg} alt={t("Trụ sở Công ty TNHH TMDV Song Nhật")} />
        </div>
      </header>

      <section className="stats-grid dashboard-stats" aria-label={t("Chỉ số tổng quan")} aria-busy={loading || kpis.loading}>
        <StatCard label={t("Tổng ticket đang mở")} value={count(openTickets?.length)} loading={loading} helper={hasTicketData ? t('Ticket chưa hoàn tất') : t(noData)} icon={Ticket} tone="blue" />
        <StatCard label={t("Chờ duyệt & thẩm định")} value={count(pending)} loading={loading} helper={t("Sắp hết hạn trong 1 ngày · chưa có dữ liệu")} icon={Clock3} tone="orange" />
        <StatCard label={t("Cảnh báo an toàn / HOLD")} value="—" helper={openTickets ? t(`Nguy hiểm: ${count(openTickets.filter(ticket => ticket.safetyLabel).length)} · HOLD: chưa có dữ liệu`) : t(noData)} icon={ShieldAlert} tone="red" />
        <StatCard label={t("Tỷ lệ hỗ trợ hữu ích")} value={kpis.usefulRate === null ? '—' : formatKpiRate(kpis.usefulRate)} loading={kpis.loading} helper={t(`Mục tiêu ≥ 80% · ${t(kpis.usefulHelper)}`)} icon={ThumbsUp} tone="green" />
      </section>

      <div className="dashboard-panels">
        <DashboardPriorityQueue tickets={openTickets} loading={loading} />
        <section className="panel dashboard-outcomes" aria-labelledby="dashboard-outcomes-title">
          <h2 id="dashboard-outcomes-title" className="enterprise-icon-title"><PieChart size={21} aria-hidden="true" /> {t("Phân tách kết quả xử lý (REV 05)")}</h2>
          <div className="dashboard-outcome-content">
            <div className="dashboard-outcome-ring" aria-hidden="true">—</div>
            <dl className="dashboard-details">
              <div><dt>{t("Đóng hành chính")}</dt><dd>—</dd></div>
              <div><dt>{t("Khách hàng xác nhận")}</dt><dd>—</dd></div>
            </dl>
          </div>
          <p className="subtitle">{t("Chưa có dữ liệu tổng hợp REV 05.")}</p>
        </section>
      </div>

      <div className="dashboard-operations">
        <TicketTrend title={t("Xu hướng tiếp nhận 8 ngày")} loading={loading} unavailable={!hasTicketData && !loading} dashboard />
        <section className="panel" aria-labelledby="dashboard-batch-title">
          <h2 id="dashboard-batch-title" className="enterprise-icon-title"><BookOpen size={21} aria-hidden="true" /> {t("Batch & Tri thức")}</h2>
          <dl className="dashboard-details">
            <div><dt>{t("Tri thức (đoạn)")}</dt><dd>— / 300</dd></div>
            <div><dt>Quarantine</dt><dd>—</dd></div>
            <div><dt>{t("Batch gần nhất")}</dt><dd>{t(summary.batchLabel)}</dd></div>
          </dl>
          {summary.status === 'unavailable' && <p className="subtitle">{t("Chưa có nguồn dữ liệu tổng hợp.")}</p>}
          {summary.status === 'error' && <button type="button" className="secondary-button" onClick={summary.retry}>{t("Thử tải lại")}</button>}
        </section>
        <section className="panel" aria-labelledby="dashboard-quota-title">
          <h2 id="dashboard-quota-title" className="enterprise-icon-title"><Database size={21} aria-hidden="true" /> {t("Hạn mức tháng")}</h2>
          <dl className="dashboard-details">
            <div><dt>{t("Gói Copilot")}</dt><dd>— / 800</dd></div>
            <div><dt>{t("Lượt gọi AI")}</dt><dd>— / 1.600</dd></div>
            <div><dt>{t("Độ trễ P95")}</dt><dd>—</dd></div>
          </dl>
          <p className="subtitle">{t(noData)}</p>
        </section>
      </div>
    </div>
  )
}
