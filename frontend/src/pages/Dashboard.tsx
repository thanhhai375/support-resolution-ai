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

function getOutcomeGradient(lifecycle: Record<typeof outcomeStatuses[number], number>, total: number) {
  let cumulative = 0
  const stops: string[] = []
  for (const status of outcomeStatuses) {
    const value = lifecycle[status]
    if (!value) continue
    const start = cumulative / total * 100
    cumulative += value
    const color = `var(--outcome-${status})`
    stops.push(`${color} ${start}%`, `${color} ${cumulative / total * 100}%`)
  }
  return `conic-gradient(${stops.join(', ')})`
}

export default function Dashboard() {
  const t = useTranslate()
  const english = useSettings().language === 'en'
  const { role } = useAuth()
  const canViewGovernance = role === 'MANAGER' || role === 'ADMIN'
  const { loading: ticketsLoading, ticketLoadFailed, dataSource } = useTickets()
  const summary = useDashboardSummary()
  const budget = summary.budget.status === 'success' ? summary.budget.data : null
  const loading = summary.status === 'loading'
  const kpis = summary.data?.kpis
  const health = summary.data?.operations_health
  const lifecycle = loading ? undefined : summary.data?.outcome_lifecycle
  const outcomeTotal = lifecycle
    ? outcomeStatuses.reduce((sum, status) => sum + lifecycle[status], 0)
    : undefined
  const outcomeGradient = lifecycle && outcomeTotal ? getOutcomeGradient(lifecycle, outcomeTotal) : undefined
  const numberFormat = new Intl.NumberFormat(english ? 'en-GB' : 'vi-VN')
  const count = (value?: number | null) => value == null ? '—' : numberFormat.format(value)
  const outcomeLabel = count(outcomeTotal)
  const freshness = summary.batchStatus === 'fresh' ? (english ? 'Fresh' : 'Còn mới')
    : summary.batchStatus === 'stale' ? (english ? 'Stale' : 'Quá hạn') : '—'
  const killSwitch = health?.ai_generation_enabled == null ? '—'
    : health.ai_generation_enabled ? (english ? 'Off' : 'Tắt') : (english ? 'On' : 'Bật')

  function quotaRow(label: string, used?: number | null, cap?: number | null) {
    const ratio = used != null && used >= 0 && cap != null && cap > 0 ? used / cap : null
    const overZeroCap = cap === 0 && used != null && used > 0
    const tone = overZeroCap || (ratio != null && ratio >= 1) ? 'limit'
      : ratio == null ? undefined : ratio >= 0.8 ? 'warning' : 'normal'
    const width = overZeroCap ? 100 : Math.min(100, (ratio ?? 0) * 100)
    const rounded = ratio == null ? null : Math.round(ratio * 1000) / 10
    const percent = ratio == null || rounded == null ? '—'
      : rounded === 0 && ratio > 0 ? `<${count(0.1)}%`
      : rounded === 80 && ratio < 0.8 ? '<80%'
      : rounded === 100 && ratio < 1 ? '<100%'
      : rounded === 100 && ratio > 1 ? '>100%'
      : `${count(rounded)}%`

    return (
      <div className="dashboard-quota-row" data-tone={tone}>
        <dt>{label}</dt>
        <dd>
          {count(used)} / {count(cap)} <span className="dashboard-quota-percent">{percent}</span>
          <span className="dashboard-quota-track" aria-hidden="true">
            <span style={{ width: `${width}%` }} />
          </span>
        </dd>
      </div>
    )
  }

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
          <div className="dashboard-outcome-content" aria-busy={loading}>
            <div className="dashboard-outcome-ring">
              <span aria-hidden="true" style={{ backgroundImage: outcomeGradient }} />
              <span style={{ fontSize: `min(1em, 110cqi / ${outcomeLabel.length})` }}>{outcomeLabel}</span>
            </div>
            <dl className="dashboard-details">
              {outcomeStatuses.map(status => (
                <div key={status}>
                  <dt>
                    <span className="dashboard-outcome-dot" aria-hidden="true" style={{ backgroundColor: `var(--outcome-${status})` }} />
                    {outcomeLabels[status][english ? 1 : 0]}
                  </dt>
                  <dd>{count(lifecycle?.[status])}</dd>
                </div>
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
            <div>
              <dt>{english ? 'Data freshness' : 'Độ tươi dữ liệu'}</dt>
              <dd><span className="dashboard-freshness" data-status={summary.batchStatus}>{freshness}</span></dd>
            </div>
            <div><dt>{english ? 'Accepted' : 'Đã tiếp nhận'}</dt><dd>{count(health?.last_batch_accepted)}</dd></div>
            <div><dt>{english ? 'Quarantined' : 'Đã cách ly'}</dt><dd>{count(health?.last_batch_quarantined)}</dd></div>
            <div><dt>{t("Tri thức (đoạn)")}</dt><dd>{count(health?.active_approved_passages)} / {count(health?.passage_cap)}</dd></div>
          </dl>
          {summary.status === 'unavailable' && <p className="subtitle">{t("Chưa có nguồn dữ liệu tổng hợp.")}</p>}
          {summary.status === 'error' && <button type="button" className="secondary-button" onClick={summary.retry}>{t("Thử tải lại")}</button>}
        </section>
        <section className="panel" aria-labelledby="dashboard-quota-title" aria-busy={summary.budget.status === 'loading'}>
          <h2 id="dashboard-quota-title" className="enterprise-icon-title"><Database size={21} aria-hidden="true" /> {canViewGovernance ? t("Hạn mức tháng") : english ? 'Operations' : 'Vận hành'}</h2>
          <dl className="dashboard-details">
            {canViewGovernance && <>
              {quotaRow(t("Gói Copilot"), budget?.package_count, budget?.max_monthly_packages)}
              {quotaRow(t("Lượt gọi AI"), budget?.total_calls, budget?.max_monthly_calls)}
              {quotaRow(t("Chi phí (VND)"), budget?.estimated_cost_vnd, budget?.max_monthly_cost_vnd)}
              <div><dt>Kill-Switch</dt><dd>{killSwitch}</dd></div>
            </>}
            <div><dt>{english ? 'Active revocations' : 'Lệnh thu hồi còn hiệu lực'}</dt><dd>{count(health?.active_revocations)}</dd></div>
            <div><dt>{t("Độ trễ P95")}</dt><dd>{health?.p95_latency_ms == null ? '—' : `${count(health.p95_latency_ms)} ms`}</dd></div>
          </dl>
          {canViewGovernance && summary.budget.status === 'loading' && <p className="subtitle" role="status">{t('Đang tải hạn mức…')}</p>}
          {canViewGovernance && summary.budget.status === 'error' && <>
            <p className="subtitle" role="alert">{t('Không tải được hạn mức')} · {t(summary.budget.message)}</p>
            <button type="button" className="secondary-button" onClick={summary.retryBudget}>{t('Thử lại')}</button>
          </>}
        </section>
      </div>
    </div>
  )
}
