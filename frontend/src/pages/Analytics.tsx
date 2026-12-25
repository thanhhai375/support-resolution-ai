import { useSettings, useTranslate } from '../preferences/settings'
import { useEffect, useState } from 'react'
import { ChartNoAxesCombined, CheckCircle2, Clock3, ListFilter, ShieldAlert, Sparkles, Ticket } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import StatCard from '../components/StatCard'
import CountUp from '../components/CountUp'
import TicketSourceNotice from '../components/TicketSourceNotice'
import TicketTrend from '../components/TicketTrend'
import WorkspaceState from '../components/WorkspaceState'
import WorkspacePageHeader from '../components/WorkspacePageHeader'
import { formatKpiRate, useDashboardKpis } from '../context/DashboardKpisProvider'
import { useTickets } from '../context/TicketsProvider'
import { getTicketOptions } from '../services/ticketService'
import './analytics.css'

function useReportNumbers() {
  const locale = useSettings().language === 'en' ? 'en-GB' : 'vi-VN'
  const numbers = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 })
  function share(count: number, total: number) {
    if (!total) return '—'
    const percent = count / total * 100
    if (percent > 0 && percent < 0.1) return `<${numbers.format(0.1)}%`
    if (percent > 99.9 && percent < 100) return `>${numbers.format(99.9)}%`
    return `${numbers.format(percent)}%`
  }
  return { formatCount: numbers.format, share }
}

type CategoryCount = { id: string; name: string; count: number }
type CategoryReport = { categories: CategoryCount[] } | { error: true }

function CategoryRanking({ token, total }: { token: string; total: number }) {
  const t = useTranslate()
  const { formatCount, share } = useReportNumbers()
  const [report, setReport] = useState<CategoryReport | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    const base = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

    async function loadCategories() {
      try {
        const { categories } = await getTicketOptions()
        if (signal.aborted) return

        const counts = await Promise.all(categories.map(async category => {
          const search = new URLSearchParams({ category_id: category.id, page: '0', size: '1' })
          const response = await fetch(`${base}/api/tickets?${search}`, {
            headers: { Authorization: `Bearer ${token}` },
            signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]),
          })
          if (!response.ok) throw new Error('Không tải được số lượng ticket theo danh mục.')
          const payload = await response.json()
          if (!Number.isSafeInteger(payload?.total) || payload.total < 0) {
            throw new Error('Số lượng ticket theo danh mục không hợp lệ.')
          }
          return { ...category, count: payload.total as number }
        }))

        if (signal.aborted) return
        setReport({
          categories: counts.filter(category => category.count > 0)
            .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name, 'vi'))
            .slice(0, 5),
        })
      } catch {
        if (signal.aborted) return
        controller.abort()
        setReport({ error: true })
      }
    }

    void loadCategories()
    return () => controller.abort()
  }, [token])

  if (!report) return <WorkspaceState status="loading" title={t("Đang tải danh mục…")} compact />
  if ('error' in report) return <WorkspaceState status="error" title={t("Không tải được dữ liệu danh mục")} compact />
  if (report.categories.length === 0) {
    return <WorkspaceState title={t("Chưa có ticket theo danh mục")} compact />
  }

  return (
    <ol className="analytics-category-list">
      {report.categories.map(category => (
        <li key={category.id} title={`${category.name} · ${formatCount(category.count)} / ${formatCount(total)} · ${share(category.count, total)}`}>
          <div className="analytics-category-label">
            <span>{category.name}</span>
            <span><strong>{formatCount(category.count)}</strong> ticket · {share(category.count, total)}</span>
          </div>
          <progress className="sr-only" max={total} value={category.count} aria-label={category.name} />
          <div className="analytics-category-track" aria-hidden="true">
            <span className="analytics-category-fill" style={{ width: `${Math.min(100, category.count / total * 100)}%` }} />
          </div>
        </li>
      ))}
    </ol>
  )
}

function ResolutionChart({ resolved, total, available }: { resolved: number; total: number; available: boolean }) {
  const t = useTranslate()
  const { formatCount, share } = useReportNumbers()
  const percent = total ? resolved / total * 100 : 0
  const hasRate = available && total > 0
  const unresolved = total - resolved

  return (
    <section className="panel analytics-resolution" aria-labelledby="analytics-resolution-title">
      <div className="enterprise-section-heading">
        <div>
          <h2 id="analytics-resolution-title">{t("Tỷ lệ ticket đã giải quyết")}</h2>
          <p className="subtitle">{t("Tính trên tổng số ticket đã ghi nhận")}</p>
        </div>
        <span className="enterprise-icon is-success"><CheckCircle2 size={22} aria-hidden="true" /></span>
      </div>
      <div className="analytics-resolution-body">
        <div className="analytics-donut" data-available={hasRate}
          title={hasRate ? `${t("Đã giải quyết")} · ${formatCount(resolved)} / ${formatCount(total)} · ${share(resolved, total)}` : undefined}>
          <svg viewBox="0 0 120 120" aria-hidden="true">
            <circle className="analytics-donut-track" cx="60" cy="60" r="50" />
            {hasRate && percent > 0 && (
              <circle className="analytics-donut-fill" cx="60" cy="60" r="50" pathLength="100"
                strokeDasharray={`${percent} ${100 - percent}`} transform="rotate(-90 60 60)" />
            )}
          </svg>
          <strong>{hasRate ? share(resolved, total) : '—'}</strong>
        </div>
        <dl className="analytics-resolution-legend">
          <div><dt><i aria-hidden="true" /> {t("Đã giải quyết")}</dt><dd>{available ? formatCount(resolved) : '—'}{hasRate && <small>{share(resolved, total)}</small>}</dd></div>
          <div><dt><i aria-hidden="true" /> {t("Chưa giải quyết")}</dt><dd>{available ? formatCount(unresolved) : '—'}{hasRate && <small>{share(unresolved, total)}</small>}</dd></div>
        </dl>
      </div>
      {available && !hasRate && <p className="subtitle">{t("Chưa có ticket để tính tỷ lệ.")}</p>}
    </section>
  )
}

export default function Analytics() {
  const t = useTranslate()
  const { formatCount } = useReportNumbers()
  const { token } = useAuth()
  const { metrics, tickets, loading, dataSource, ticketLoadFailed } = useTickets()
  const kpis = useDashboardKpis()
  const unavailable = loading || ticketLoadFailed || dataSource !== 'api'
  const displayValue = (value: number) => unavailable ? '—' : formatCount(value)
  const count = (value: number) => (progress: number) => formatCount(Math.round(value * progress))
  const responseTimes = tickets
    .map(ticket => ticket.responseTimeMinutes)
    .filter((value): value is number => value !== null && Number.isFinite(value))
  const averageResponse = responseTimes.length
    ? Math.round(responseTimes.reduce((sum, value) => sum + value, 0) / responseTimes.length)
    : null
  const aiSolved = tickets.filter(ticket => ticket.status === 'AI_SOLVED').length

  return (
    <div className="enterprise-page enterprise-dashboard analytics-page workspace-page" aria-busy={loading}>
      <WorkspacePageHeader title={t("Báo cáo & Thống kê")} description={t("Theo dõi ticket tiếp nhận, tiến độ giải quyết và kết quả hỗ trợ của AI.")} icon={ChartNoAxesCombined} />

      <TicketSourceNotice />
      {ticketLoadFailed && <WorkspaceState status="error" title={t("Không tải được dữ liệu ticket")} description={t("Tải lại trang để thử kết nối lại.")} compact />}

      <CountUp enabled={!unavailable && dataSource === 'api' && metrics.total > 0}>
        <div className="stats-grid dashboard-stats">
          <StatCard label={t("Tổng số ticket")} value={displayValue(metrics.total)} count={count(metrics.total)} loading={loading} helper={t("Tất cả yêu cầu đã ghi nhận")} icon={Ticket} tone="blue" />
          <StatCard label={t("Chờ duyệt")} value={displayValue(metrics.pendingReview)} count={count(metrics.pendingReview)} loading={loading} helper={t("Đang chờ nhân viên xác nhận")} icon={Clock3} tone="orange" />
          <StatCard label={t("Cảnh báo khẩn cấp")} value={displayValue(metrics.safetyAlerts)} count={count(metrics.safetyAlerts)} loading={loading} helper={t("Cần ưu tiên xử lý an toàn")} icon={ShieldAlert} tone="red" />
          <StatCard label={t("Đã giải quyết")} value={displayValue(metrics.resolved)} count={count(metrics.resolved)} loading={loading} helper={t("Đã hoàn tất xử lý")} icon={CheckCircle2} tone="green" />
        </div>
      </CountUp>

      <div className="analytics-grid">
        <TicketTrend title={t("Số lượng ticket theo ngày")} loading={loading} unavailable={unavailable && !loading} />
        <ResolutionChart total={metrics.total} resolved={metrics.resolved} available={!unavailable} />
      </div>

      <div className="analytics-secondary-grid">
        <section className="panel analytics-categories" aria-labelledby="analytics-categories-title">
          <div className="enterprise-section-heading">
            <div>
              <h2 id="analytics-categories-title">{t("Top danh mục yêu cầu")}</h2>
              <p className="subtitle">{t("Xếp theo số ticket trong từng danh mục")}</p>
            </div>
            <span className="enterprise-icon"><ListFilter size={22} aria-hidden="true" /></span>
          </div>
          {loading ? <WorkspaceState status="loading" title={t("Đang tải dữ liệu ticket…")} compact />
            : !ticketLoadFailed && dataSource === 'api' && token && metrics.total > 0
              ? <CategoryRanking key={`${token}:${metrics.total}`} token={token} total={metrics.total} />
              : <WorkspaceState title={!unavailable && metrics.total === 0 ? t("Chưa có ticket theo danh mục") : t("Chưa có dữ liệu danh mục")} compact />}
        </section>

        <section className="panel analytics-assistance" aria-labelledby="analytics-assistance-title">
          <div className="enterprise-section-heading">
            <h2 id="analytics-assistance-title">{t("Hiệu quả hỗ trợ AI")}</h2>
            <span className="enterprise-icon"><Sparkles size={22} aria-hidden="true" /></span>
          </div>
          <dl className="analytics-detail-list">
            <div>
              <dt>{t("Tỷ lệ hỗ trợ hữu ích")}</dt>
              <dd aria-busy={kpis.loading}>
                <strong className={kpis.loading ? 'analytics-kpi-loading stat-value--loading' : undefined}>
                  <span>{kpis.usefulRate === null ? '—' : formatKpiRate(kpis.usefulRate)}</span>
                </strong>
                <small>{t(kpis.usefulHelper)}</small>
              </dd>
            </div>
            <div>
              <dt>{t("Ticket ở trạng thái AI Solved")}</dt>
              <dd>{!unavailable
                ? <strong>{formatCount(aiSolved)} / {formatCount(metrics.total)}</strong>
                : <><strong>—</strong><small>{loading ? t('Đang tải') : t('Chưa có dữ liệu')}</small></>}</dd>
            </div>
          </dl>
        </section>
        <section className="panel analytics-response-card" aria-labelledby="analytics-response-title">
          <h2 id="analytics-response-title" className="enterprise-icon-title"><Clock3 size={20} aria-hidden="true" /> {t("Thời gian phản hồi trung bình")}</h2>
          <strong>{!unavailable && averageResponse !== null ? t(`${formatCount(averageResponse)} phút`) : '—'}</strong>
          <p className="subtitle">{!unavailable && averageResponse !== null
            ? t('Tính trên các ticket có thời gian phản hồi')
            : loading ? t('Đang tải dữ liệu ticket') : t('Chưa có dữ liệu thời gian phản hồi')}</p>
        </section>
      </div>
    </div>
  )
}
