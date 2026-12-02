import { memo } from 'react'

import { CalendarDays, ChartNoAxesColumnIncreasing } from 'lucide-react'
import WorkspaceState from './WorkspaceState'
import { useTickets } from '../context/TicketsProvider'

export default memo(function TicketTrend({
  title = 'Xu hướng ticket theo thời gian',
  loading = false,
  unavailable = false,
}: {
  title?: string
  loading?: boolean
  unavailable?: boolean
}) {
  const { tickets } = useTickets()

  const end = new Date()
  end.setHours(0, 0, 0, 0)

  const days = Array.from({ length: 8 }, (_, index) => {
    const day = new Date(end)
    day.setDate(day.getDate() - (7 - index))

    const next = new Date(day)
    next.setDate(next.getDate() + 1)

    const count = tickets.filter(ticket => {
      const date = new Date(ticket.createdAt).getTime()
      return Number.isFinite(date)
        && date >= day.getTime()
        && date < next.getTime()
    }).length

    return {
      label: day.toLocaleDateString('vi-VN', {
        day: '2-digit',
        month: '2-digit',
      }),
      count,
    }
  })

  const step = Math.max(1, Math.ceil(Math.max(...days.map(day => day.count)) / 4))
  const ticks = [4, 3, 2, 1, 0].map(level => level * step)
  const scale = 4 * step
  const totalLast8Days = days.reduce((total, day) => total + day.count, 0)

  return (
    <section className="panel trend-panel">
      <div className="enterprise-section-heading">
        <div>
          <h2>{title}</h2>
          <p className="subtitle">Ticket mới theo ngày</p>
        </div>
        <span className="enterprise-tag"><CalendarDays size={15} aria-hidden="true" /> 8 ngày gần nhất</span>
      </div>
      <p className="trend-total"><strong>{loading || unavailable ? '—' : totalLast8Days.toLocaleString('vi-VN')}</strong> ticket tiếp nhận</p>

      {loading && (
        <div className="trend-skeleton">
          <p className="sr-only" role="status">Đang tải xu hướng</p>
          <span className="motion-skeleton" aria-hidden="true" />
        </div>
      )}
      {unavailable && <WorkspaceState status="error" title="Chưa có dữ liệu biểu đồ" compact />}
      {!loading && !unavailable && totalLast8Days === 0 && (
        <div className="trend-empty" role="status">
          <ChartNoAxesColumnIncreasing size={24} aria-hidden="true" />
          <strong>Chưa có ticket mới trong 8 ngày qua</strong>
          <span>Biểu đồ sẽ hiển thị khi có ticket được tiếp nhận trong khoảng này.</span>
        </div>
      )}
      {!loading && !unavailable && totalLast8Days > 0 && (
        <div
          className="ticket-trend-figure"
          role="img"
          aria-label={`Ticket theo ngày: ${days.map(day => `${day.label}: ${day.count}`).join(', ')}`}
        >
          <div className="ticket-trend-axis" aria-hidden="true">
            {ticks.map((tick, index) => <span key={tick} style={{ top: `${index * 25}%` }}>{tick.toLocaleString('vi-VN')}</span>)}
          </div>
          <div className="ticket-trend-chart" aria-hidden="true">
            {days.map(day => (
              <div className="ticket-trend-column" key={day.label}>
                <div className="ticket-trend-plot">
                  {day.count > 0 && <div className="ticket-trend-bar" title={`${day.label}: ${day.count} ticket`}
                    style={{ height: `${day.count / scale * 100}%` }}>
                    <b>{day.count}</b>
                  </div>}
                </div>
                <small>{day.label}</small>
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  )
})
