import { memo, useEffect, useMemo, useRef, useState } from 'react'
import type { Ticket } from '../types/ticket'

import { CalendarDays, ChartNoAxesColumnIncreasing } from 'lucide-react'
import WorkspaceState from './WorkspaceState'
import { useTickets } from '../context/TicketsProvider'

function getRecentDays(tickets: Ticket[], today: number) {
  const days = Array.from({ length: 8 }, (_, index) => {
    const date = new Date(today)
    date.setDate(date.getDate() - (7 - index))
    return {
      id: date.getTime(),
      label: date.toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit' }),
      count: 0,
    }
  })
  const buckets = new Map(days.map(day => [day.id, day]))
  for (const ticket of tickets) {
    const date = new Date(ticket.createdAt)
    const day = buckets.get(date.setHours(0, 0, 0, 0))
    if (day) day.count += 1
  }
  return days
}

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
  const today = new Date().setHours(0, 0, 0, 0)
  const days = useMemo(() => getRecentDays(tickets, today), [tickets, today])
  const [activeDay, setActiveDay] = useState<number | null>(null)
  const figure = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (activeDay === null) return
    function dismissOutside(event: PointerEvent) {
      if (event.target instanceof Node && !figure.current?.contains(event.target)) setActiveDay(null)
    }
    function dismissOnEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') setActiveDay(null)
    }
    document.addEventListener('pointerdown', dismissOutside)
    document.addEventListener('keydown', dismissOnEscape)
    return () => {
      document.removeEventListener('pointerdown', dismissOutside)
      document.removeEventListener('keydown', dismissOnEscape)
    }
  }, [activeDay])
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
        <div ref={figure} className="ticket-trend-figure" role="group" aria-label="Số ticket trong 8 ngày gần nhất">
          <div className="ticket-trend-axis" aria-hidden="true">
            {ticks.map((tick, index) => <span key={tick} style={{ top: `${index * 25}%` }}>{tick.toLocaleString('vi-VN')}</span>)}
          </div>
          <div className="ticket-trend-chart">
            {days.map(day => {
              const label = `${day.label} · ${day.count.toLocaleString('vi-VN')} ticket`
              return (
                <button
                  type="button"
                  className="ticket-trend-column"
                  key={day.id}
                  aria-label={label}
                  onPointerEnter={event => { if (event.pointerType === 'mouse') setActiveDay(day.id) }}
                  onPointerLeave={event => {
                    if (event.pointerType === 'mouse' && !event.currentTarget.matches(':focus-visible')) setActiveDay(null)
                  }}
                  onFocus={event => { if (event.currentTarget.matches(':focus-visible')) setActiveDay(day.id) }}
                  onBlur={() => setActiveDay(null)}
                  onClick={event => setActiveDay(current => event.detail && current === day.id ? null : day.id)}
                >
                  <span className="ticket-trend-plot" aria-hidden="true">
                    {day.count > 0 && <span className="ticket-trend-bar" style={{ height: `${day.count / scale * 100}%` }}>
                      <b>{day.count}</b>
                    </span>}
                  </span>
                  <small aria-hidden="true">{day.label}</small>
                  {activeDay === day.id && <span className="ticket-trend-tooltip" role="tooltip">{label}</span>}
                </button>
              )
            })}
          </div>
        </div>
      )}
    </section>
  )
})
