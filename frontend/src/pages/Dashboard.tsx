import { useSettings, useTranslate } from '../preferences/settings'
import { BookOpen, Clock3, Database, Layers3, List, PieChart, ShieldAlert, ThumbsUp, Ticket } from 'lucide-react'
import { Link } from 'react-router-dom'
import loginHeroBg from '../assets/songnhat/login-hero-bg.jpg'
import DashboardPriorityQueue from '../components/DashboardPriorityQueue'
import StatCard from '../components/StatCard'
import TicketTrend from '../components/TicketTrend'
import { useAuth } from '../auth/AuthProvider'
import { useDashboardSummary } from '../context/DashboardSummaryProvider'
import { useTickets } from '../context/TicketsProvider'
import { outcomeStatuses } from '../services/dashboardSummaryService'

const outcomeLabels: Record<typeof outcomeStatuses[number], [string, string]> = {
  draft: ['Bản nháp', 'Draft'],
  approved: ['Đã duyệt', 'Approved'],
  exported: ['Đã xuất', 'Exported'],
  action_reported: ['Đã báo cáo hành động', 'Action reported'],
  action_verified: ['Đã xác minh hành động', 'Action verified'],
  awaiting_customer: ['Chờ khách hàng', 'Awaiting customer'],
  customer_confirmed_resolved: ['Khách xác nhận đã xử lý', 'Customer confirmed resolution'],
  administratively_closed: ['Đóng hành chính', 'Administrative closure'],
  reopened: ['Đã mở lại', 'Reopened'],
}

export default function Dashboard() {
  const t = useTranslate()
  const english = useSettings().language === 'en'
  const { role } = useAuth()
  const canViewGovernance = role === 'MANAGER' || role === 'ADMIN'
  const { loading: ticketsLoading, ticketLoadFailed, dataSource } = useTickets()
  const summary = useDashboardSummary()
  const loading = summary.status === 'loading'
  const kpis = summary.data?.kpis
  const health = summary.data?.operations_health
  const lifecycle = summary.data?.outcome_lifecycle
  const numberFormat = new Intl.NumberFormat(english ? 'en-GB' : 'vi-VN')
  const count = (value?: number | null) => value == null ? '—' : numberFormat.format(value)
  const freshness = summary.batchStatus === 'fresh' ? (english ? 'Fresh' : 'Còn mới')
    : summary.batchStatus === 'stale' ? (english ? 'Stale' : 'Quá hạn') : '—'
  const killSwitch = health?.ai_generation_enabled == null ? '—'
    : health.ai_generation_enabled ? (english ? 'Off' : 'Tắt') : (english ? 'On' : 'Bật')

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

      <section className="stats-grid dashboard-stats" aria-label={t("Chỉ số tổng quan")} aria-busy={loading}>
        <StatCard label={t("Tổng ticket đang mở")} value={count(kpis?.open_tickets)} loading={loading}
          helper={`${english ? 'New in latest batch' : 'Mới trong Batch gần nhất'} · ${count(kpis?.new_in_latest_batch)}`} icon={Ticket} tone="blue" />
        <StatCard label={t("Chờ duyệt & thẩm định")} value={count(kpis?.pending_review_count)} loading={loading}
          helper={`${english ? 'Expiring within 24h' : 'Sắp hết hạn trong 24 giờ'} · ${count(kpis?.expiring_within_24h_count)}`} icon={Clock3} tone="orange" />
        <StatCard label={t("Cảnh báo an toàn / HOLD")} loading={loading}
          value={kpis ? `${count(kpis.hazard_escalated_count)} / ${count(kpis.hold_count)}` : '—'}
          helper={`${t('Nguy hiểm')} / HOLD`} icon={ShieldAlert} tone="red" />
        <StatCard label={t("Tỷ lệ hỗ trợ hữu ích")} loading={loading}
          value={kpis?.useful_assistance_rate == null ? '—' : `${count(kpis.useful_assistance_rate)}%`}
          helper={`${english ? 'Useful packages' : 'Gói hữu ích'} · ${count(kpis?.useful_packages)} / ${count(kpis?.total_packages)}`} icon={ThumbsUp} tone="green" />
      </section>

      <div className="dashboard-panels">
        <DashboardPriorityQueue tickets={summary.data?.priority_queue ?? null} loading={loading} />
        <section className="panel dashboard-outcomes" aria-labelledby="dashboard-outcomes-title">
          <h2 id="dashboard-outcomes-title" className="enterprise-icon-title"><PieChart size={21} aria-hidden="true" /> {t("Phân tách kết quả xử lý (REV 05)")}</h2>
          <div className="dashboard-outcome-content">
            <div className="dashboard-outcome-ring" aria-hidden="true">{count(kpis?.total_packages)}</div>
            <dl className="dashboard-details">
              {outcomeStatuses.map(status => (
                <div key={status}><dt>{outcomeLabels[status][english ? 1 : 0]}</dt><dd>{count(lifecycle?.[status])}</dd></div>
              ))}
            </dl>
          </div>
          {!loading && !lifecycle && <p className="subtitle">{t("Chưa có dữ liệu tổng hợp REV 05.")}</p>}
        </section>
      </div>

      <div className="dashboard-operations">
        <TicketTrend title={t("Xu hướng tiếp nhận 8 ngày")} loading={ticketsLoading} unavailable={!ticketsLoading && (ticketLoadFailed || dataSource !== 'api')} dashboard />
        <section className="panel" aria-labelledby="dashboard-batch-title">
          <h2 id="dashboard-batch-title" className="enterprise-icon-title"><BookOpen size={21} aria-hidden="true" /> {t("Batch & Tri thức")}</h2>
          <dl className="dashboard-details">
            <div><dt>{t("Batch gần nhất")}</dt><dd>{t(summary.batchLabel)}</dd></div>
            <div><dt>{english ? 'Data freshness' : 'Độ tươi dữ liệu'}</dt><dd>{freshness}</dd></div>
            <div><dt>{english ? 'Accepted' : 'Đã tiếp nhận'}</dt><dd>{count(health?.last_batch_accepted)}</dd></div>
            <div><dt>{english ? 'Quarantined' : 'Đã cách ly'}</dt><dd>{count(health?.last_batch_quarantined)}</dd></div>
            <div><dt>{t("Tri thức (đoạn)")}</dt><dd>{count(health?.active_approved_passages)} / {count(health?.passage_cap)}</dd></div>
          </dl>
          {summary.status === 'unavailable' && <p className="subtitle">{t("Chưa có nguồn dữ liệu tổng hợp.")}</p>}
          {summary.status === 'error' && <button type="button" className="secondary-button" onClick={summary.retry}>{t("Thử tải lại")}</button>}
        </section>
        <section className="panel" aria-labelledby="dashboard-quota-title">
          <h2 id="dashboard-quota-title" className="enterprise-icon-title"><Database size={21} aria-hidden="true" /> {canViewGovernance ? t("Hạn mức tháng") : english ? 'Operations' : 'Vận hành'}</h2>
          <dl className="dashboard-details">
            {canViewGovernance && <>
              <div><dt>{t("Gói Copilot")}</dt><dd>{count(health?.monthly_packages_used)} / {count(health?.monthly_package_cap)}</dd></div>
              <div><dt>{t("Lượt gọi AI")}</dt><dd>{count(health?.monthly_calls_used)} / {count(health?.monthly_call_cap)}</dd></div>
              <div><dt>{english ? 'Cost (VND)' : 'Chi phí (VND)'}</dt><dd>{count(health?.monthly_cost_vnd)} / {count(health?.monthly_cost_cap_vnd)}</dd></div>
              <div><dt>Kill-Switch</dt><dd>{killSwitch}</dd></div>
            </>}
            <div><dt>{english ? 'Active revocations' : 'Lệnh thu hồi còn hiệu lực'}</dt><dd>{count(health?.active_revocations)}</dd></div>
            <div><dt>{t("Độ trễ P95")}</dt><dd>{health?.p95_latency_ms == null ? '—' : `${count(health.p95_latency_ms)} ms`}</dd></div>
          </dl>
        </section>
      </div>
    </div>
  )
}
