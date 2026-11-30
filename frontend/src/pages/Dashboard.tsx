import StatCard from '../components/StatCard'
import TicketTrend from '../components/TicketTrend'
import { useTickets } from '../context/TicketsProvider'


export interface DashboardMetrics {
  total: number
  pendingReview: number
  hazardEscalated: number
  resolved: number
}

export default function Dashboard({ metrics, loading }: { metrics: DashboardMetrics; loading: boolean }) {
  const value = (number: number) => loading ? '—' : number.toLocaleString('vi-VN')
  const getPercent = (count: number) =>
    metrics.total > 0
      ? Math.round((count / metrics.total) * 100)
      : 0

  const { tickets, dataSource } = useTickets()

  const safetyAlertCount = tickets.filter(
  ticket => ticket.safetyLabel
).length

const safetyAlertRate =
  loading || metrics.total === 0
    ? '—'
    : `${(
        (safetyAlertCount / metrics.total) * 100
      ).toFixed(1)}%`
  const estimatedSavedTime = loading
    ? '—'
    : `${value(metrics.resolved * 3)}–${value(metrics.resolved * 4)} phút`

  const statusItems = [
    {
      label: 'Chờ duyệt',
      count: metrics.pendingReview,
      tone: 'blue',
    },
    {
      label: 'Cảnh báo khẩn cấp',
      count: metrics.hazardEscalated,
      tone: 'red',
    },
    {
      label: 'Đã giải quyết',
      count: metrics.resolved,
      tone: 'green',
    },
  ]

  const otherCount = Math.max(
    0,
    metrics.total -
      metrics.pendingReview -
      metrics.hazardEscalated -
      metrics.resolved
  )
  return <>
<div className="page-title-row">
  <div>
    <p className="dashboard-kicker">
      SONGNHAT COPILOT / TECHNICAL SUPPORT
    </p>

    <h1>Trung tâm hỗ trợ kỹ thuật</h1>

    <p className="subtitle">
      Quản lý yêu cầu hỗ trợ động cơ, biến tần
      và theo dõi an toàn vận hành.
    </p>
  </div>

  <span className="date-filter">
    Tổng quan ticket
  </span>
</div>

    <div className="stats-grid dashboard-stats">
      <StatCard label="Tổng số ticket" value={value(metrics.total)} helper="Tất cả yêu cầu đã ghi nhận" icon="▤" tone="blue" />
      <StatCard label="Chờ duyệt" value={value(metrics.pendingReview)} helper="Ticket đang chờ nhân viên xác nhận" icon="◷" tone="orange" />
      <StatCard label="Cảnh báo khẩn cấp" value={value(metrics.hazardEscalated)} helper="Ticket cần ưu tiên xử lý an toàn" icon="⚠" tone="red" />
      <StatCard label="Đã giải quyết" value={value(metrics.resolved)} helper="Ticket đã hoàn tất xử lý" icon="✓" tone="green" />
    </div>
<section className="rfp-kpi-section">
  <div className="rfp-kpi-heading">
    <div>
      <h2>Chỉ số hiệu quả hỗ trợ kỹ thuật</h2>
      <p className="subtitle">
        Theo dõi các chỉ số KPI theo RFP Annex E.
      </p>
    </div>

    <span className="rfp-kpi-tag">
      RFP ANNEX E
    </span>
  </div>

<div className="stats-grid dashboard-stats">
  <StatCard
    label="Tổng ticket đã xử lý"
    value={value(metrics.resolved)}
    helper="Ticket ở trạng thái hoàn tất"
    icon="✓"
    tone="blue"
  />

  <StatCard
    label="Useful Assistance Rate"
    value="—"
    helper="Mục tiêu ≥ 80% · Chưa có dữ liệu đánh giá AI"
    icon="✓"
    tone="green"
  />

  <StatCard
    label="Thời gian tiết kiệm"
    value={estimatedSavedTime}
    helper="Ước tính 3–4 phút/ticket nếu tất cả ticket hoàn tất được AI hỗ trợ"
    icon="◷"
    tone="orange"
  />

  <StatCard
    label="Tỷ lệ cảnh báo an toàn"
    value={safetyAlertRate}
    helper={`${value(safetyAlertCount)}/${value(metrics.total)} ticket có cảnh báo an toàn`}
    icon="⚠"
    tone="red"
  />

  <StatCard
    label="Tỷ lệ chuyển tuyến kỹ sư"
    value="—"
    helper="Chưa có dữ liệu chuyển tuyến kỹ sư thực tế"
    icon="↗"
    tone="blue"
  />
</div>


  <p className="rfp-kpi-note">
    {loading
      ? 'Đang tải dữ liệu KPI...'
      : dataSource === 'api'
        ? 'Chỉ số tính trên danh sách ticket hiện tại có nguồn từ API.'
        : 'Đang sử dụng dữ liệu mẫu hoặc dữ liệu cục bộ.'}
    {' '}Thời gian tiết kiệm là ước tính, chưa phải
kết quả đo thực tế. Useful Assistance Rate và
tỷ lệ chuyển tuyến kỹ sư đang chờ dữ liệu từ Backend.
  </p>
</section>
    <div className="dashboard-panels">
      <TicketTrend title="Xu hướng ticket tiếp nhận" />
      <section className="panel status-panel">
        <h2>Chỉ số xử lý ticket</h2>

        <p className="status-panel-subtitle">
          Tỷ lệ theo tổng số ticket
        </p>

        <div className="status-progress-list">
          {statusItems.map(item => {
            const percent = getPercent(item.count)

            return (
              <div
                className={`status-progress-card status-progress-card--${item.tone}`}
                key={item.label}
              >
                <div className="status-progress-top">
                  <span className="status-progress-name">
                    <span
                      className="status-progress-dot"
                      aria-hidden="true"
                    />
                    {item.label}
                  </span>

                  <div className="status-progress-metrics">
                    <b>{value(item.count)}</b>
                    <span>
                      {loading ? '—' : `${percent}%`}
                    </span>
                  </div>
                </div>

                <div
                  className="status-progress-track"
                  aria-hidden="true"
                >
                  <div
                    className="status-progress-fill"
                    style={{
                      width: `${loading ? 0 : percent}%`,
                    }}
                  />
                </div>
              </div>
            )
          })}
        </div>

        <p className="status-progress-note">
          Trạng thái khác: {value(otherCount)} ticket
        </p>
      </section>
    </div>
    <section className="insight-panel">
      <strong>THEO DÕI VẬN HÀNH</strong>
      <p>{loading ? 'Đang tải dữ liệu ticket...' : `Hệ thống ghi nhận ${metrics.total} ticket, trong đó có ${metrics.pendingReview} ticket chờ duyệt, ${metrics.hazardEscalated} cảnh báo khẩn cấp và ${metrics.resolved} ticket đã giải quyết.`}</p>
      <small>Số liệu được tính trực tiếp từ danh sách ticket hiện tại.</small>
    </section>
  </>
}
