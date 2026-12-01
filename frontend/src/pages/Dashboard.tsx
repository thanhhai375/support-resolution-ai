import { ArrowRight, CalendarDays, CheckCircle2, Clock3, CornerUpRight, Database, Info, ShieldAlert, Sparkles, Ticket } from 'lucide-react'
import { useLayoutEffect, useMemo, useState } from 'react'
import type { CSSProperties } from 'react'
import { Link } from 'react-router-dom'
import StatCard from '../components/StatCard'
import TicketTrend from '../components/TicketTrend'
import TicketSourceNotice from '../components/TicketSourceNotice'
import WorkspaceState from '../components/WorkspaceState'
import { useTickets } from '../context/TicketsProvider'

export interface DashboardMetrics {
  total: number
  pendingReview: number
  hazardEscalated: number
  resolved: number
}

export default function Dashboard({ metrics, loading }: { metrics: DashboardMetrics; loading: boolean }) {
  const { tickets, dataSource, ticketLoadFailed, dashboardCountPlayed } = useTickets()
  const unavailable = loading || ticketLoadFailed
  const [countProgress, setCountProgress] = useState(1)
  const animateCounts = !unavailable && dataSource === 'api' && metrics.total > 0

  useLayoutEffect(() => {
    if (!animateCounts || dashboardCountPlayed.current) {
      setCountProgress(1)
      return
    }
    const preference = matchMedia('(prefers-reduced-motion: reduce)')
    if (preference.matches) {
      dashboardCountPlayed.current = true
      return
    }

    const started = performance.now()
    let frame: number
    setCountProgress(0)
    function tick(now: number) {
      dashboardCountPlayed.current = true
      const elapsed = Math.min(1, (now - started) / 550)
      setCountProgress(1 - (1 - elapsed) ** 3)
      if (elapsed < 1) frame = requestAnimationFrame(tick)
    }
    function finish() {
      dashboardCountPlayed.current = true
      cancelAnimationFrame(frame)
      setCountProgress(1)
    }
    frame = requestAnimationFrame(tick)
    preference.addEventListener('change', finish)
    return () => {
      cancelAnimationFrame(frame)
      preference.removeEventListener('change', finish)
    }
  }, [animateCounts, dashboardCountPlayed])

  const counting = animateCounts && countProgress < 1
  const count = (number: number) => Math.round(number * countProgress).toLocaleString('vi-VN')
  const value = (number: number) => unavailable ? '—' : number.toLocaleString('vi-VN')
  const getPercent = (count: number) =>
    metrics.total > 0 ? Math.round((count / metrics.total) * 100) : 0

  const safetyAlertCount = useMemo(() => tickets.filter(ticket => ticket.safetyLabel).length, [tickets])
  const safetyAlertRate = unavailable || metrics.total === 0
    ? '—'
    : `${((safetyAlertCount / metrics.total) * 100).toFixed(1)}%`
  const estimatedSavedTime = unavailable
    ? '—'
    : `${value(metrics.resolved * 3)}–${value(metrics.resolved * 4)} phút`

  const statusItems = [
    { label: 'Chờ duyệt', count: metrics.pendingReview, tone: 'blue' },
    { label: 'Cảnh báo khẩn cấp', count: metrics.hazardEscalated, tone: 'red' },
    { label: 'Đã giải quyết', count: metrics.resolved, tone: 'green' },
  ]
  const otherCount = Math.max(0, metrics.total - metrics.pendingReview - metrics.hazardEscalated - metrics.resolved)

  return (
    <div className="enterprise-page enterprise-dashboard" aria-busy={loading}>
      <header className="page-title-row dashboard-overview">
        <div>
          <p className="dashboard-context"><Sparkles size={15} aria-hidden="true" /> SongNhat Copilot</p>
          <h1>Tổng quan hệ thống</h1>
          <p className="subtitle">Theo dõi yêu cầu hỗ trợ động cơ, biến tần và an toàn vận hành.</p>
        </div>
        <Link className="primary-button enterprise-button" to="/tickets">
          <Ticket size={17} aria-hidden="true" /> Xem danh sách ticket <ArrowRight size={16} aria-hidden="true" />
        </Link>
      </header>

      <TicketSourceNotice />
      {ticketLoadFailed && (
        <WorkspaceState status="error" title="Không tải được dữ liệu ticket" description="Không thể tổng hợp chỉ số lúc này. Tải lại trang để thử kết nối lại." compact />
      )}

      <div className="stats-grid dashboard-stats">
        <StatCard label="Tổng số ticket" value={value(metrics.total)} animatedValue={counting ? count(metrics.total) : undefined} loading={loading} helper="Tất cả yêu cầu đã ghi nhận" icon={Ticket} tone="blue" />
        <StatCard label="Chờ duyệt" value={value(metrics.pendingReview)} animatedValue={counting ? count(metrics.pendingReview) : undefined} loading={loading} helper="Đang chờ nhân viên xác nhận" icon={Clock3} tone="orange" />
        <StatCard label="Cảnh báo khẩn cấp" value={value(metrics.hazardEscalated)} animatedValue={counting ? count(metrics.hazardEscalated) : undefined} loading={loading} helper="Cần ưu tiên xử lý an toàn" icon={ShieldAlert} tone="red" />
        <StatCard label="Đã giải quyết" value={value(metrics.resolved)} animatedValue={counting ? count(metrics.resolved) : undefined} loading={loading} helper="Đã hoàn tất xử lý" icon={CheckCircle2} tone="green" />
      </div>

      <div className="dashboard-panels">
        <TicketTrend title="Xu hướng tiếp nhận" loading={loading} unavailable={ticketLoadFailed} />
        <section className="panel status-panel" aria-labelledby="dashboard-status-title">
          <div className="enterprise-section-heading">
            <div>
              <h2 id="dashboard-status-title">Tiến độ xử lý</h2>
              <p className="subtitle">Tỷ lệ trên tổng số ticket</p>
            </div>
          </div>
          <div className="status-progress-list">
            {statusItems.map(item => {
              const percent = getPercent(item.count)
              return (
                <div className={`status-progress-card status-progress-card--${item.tone}`} key={item.label}>
                  <div className="status-progress-top">
                    <span className="status-progress-name"><i className="status-progress-dot" aria-hidden="true" />{item.label}</span>
                    <div className="status-progress-metrics"><b>{value(item.count)}</b><span>{unavailable ? '—' : `${percent}%`}</span></div>
                  </div>
                  <div className="status-progress-track" aria-hidden="true">
                    {!unavailable && <div className="status-progress-fill" style={{ '--status-progress': percent / 100 } as CSSProperties} />}
                  </div>
                </div>
              )
            })}
          </div>
          <p className="status-progress-note">Trạng thái khác <strong>{value(otherCount)} ticket</strong></p>
        </section>
      </div>

      <section className="rfp-kpi-section" aria-labelledby="rfp-heading">
        <div className="enterprise-section-heading">
          <div>
            <h2 id="rfp-heading">Hiệu quả hỗ trợ kỹ thuật</h2>
            <p className="subtitle">Theo dõi mức độ hỗ trợ và an toàn theo phụ lục E của RFP.</p>
          </div>
          <span className="enterprise-tag dashboard-source"><Database size={15} aria-hidden="true" />
            {loading ? 'Đang tải' : ticketLoadFailed ? 'Chưa tải được' : dataSource === 'api' ? 'Dữ liệu API' : 'Dữ liệu minh họa'}
          </span>
        </div>
        <div className="stats-grid rfp-kpi-grid">
          <StatCard label="Ticket đã xử lý" value={value(metrics.resolved)} animatedValue={counting ? count(metrics.resolved) : undefined} loading={loading} helper="Ở trạng thái hoàn tất" icon={CheckCircle2} tone="blue" />
          <StatCard label="Tỷ lệ hỗ trợ hữu ích" value="—" helper="Mục tiêu ≥ 80% · Chưa có đánh giá" icon={Sparkles} tone="purple" />
          <StatCard label="Thời gian tiết kiệm" value={estimatedSavedTime} animatedValue={counting ? `${count(metrics.resolved * 3)}–${count(metrics.resolved * 4)} phút` : undefined} loading={loading} helper="Ước tính 3–4 phút mỗi ticket" icon={CalendarDays} tone="orange" />
          <StatCard label="Tỷ lệ cảnh báo an toàn" value={safetyAlertRate} animatedValue={counting ? `${((safetyAlertCount / metrics.total) * 100 * countProgress).toFixed(1)}%` : undefined} loading={loading} helper={`${value(safetyAlertCount)}/${value(metrics.total)} ticket có cảnh báo`} icon={ShieldAlert} tone="red" />
          <StatCard label="Tỷ lệ chuyển tuyến kỹ sư" value="—" helper="Chưa có dữ liệu thực tế" icon={CornerUpRight} tone="blue" />
        </div>
        <p className="rfp-kpi-note"><Info size={17} aria-hidden="true" /> Ước tính thời gian giả định mọi ticket hoàn tất đều có AI hỗ trợ. Hai chỉ số chưa có dữ liệu sẽ hiển thị dấu gạch ngang.</p>
      </section>
    </div>
  )
}
