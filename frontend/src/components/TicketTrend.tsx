import { useTranslate } from '../preferences/settings'
import { memo, useEffect, useMemo, useRef, useState } from 'react'
import type { Ticket } from '../types/ticket'

import { CalendarDays, ChartNoAxesColumnIncreasing, TrendingUp } from 'lucide-react'
import WorkspaceState from './WorkspaceState'
import { useTickets } from '../context/TicketsProvider'

const vietnamDay = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Ho_Chi_Minh' })
const UTC_DAY = 24 * 60 * 60 * 1000

function getRecentDays(tickets: Ticket[], today: string) {
  const midnight = Date.parse(today)
  const days = Array.from({ length: 8 }, (_, index) => {
    const id = new Date(midnight - (7 - index) * UTC_DAY).toISOString().slice(0, 10)
    return {
      id,
      label: `${id.slice(8)}/${id.slice(5, 7)}`,
      count: 0,
    }
  })
  const buckets = new Map(days.map(day => [day.id, day]))
  let missingDates = 0
  for (const ticket of tickets) {
    const date = Date.parse(ticket.createdAt)
    if (!Number.isFinite(date)) {
      missingDates++
      continue
    }
    const day = buckets.get(vietnamDay.format(date))
    if (day) day.count += 1
  }
  return { days, missingDates }
}

export default memo(function TicketTrend({
  title = 'Xu hướng ticket theo thời gian',
  loading = false,
  unavailable = false,
  dashboard = false,
}: {
  title?: string
  loading?: boolean
  unavailable?: boolean
  dashboard?: boolean
}) {
  const t = useTranslate()
  const { tickets } = useTickets()
  const today = vietnamDay.format(Date.now())
  const { days, missingDates } = useMemo(() => getRecentDays(tickets, today), [tickets, today])
  const noDatedTickets = missingDates > 0 && missingDates === tickets.length
  const chartUnavailable = unavailable || noDatedTickets
  const [activeDay, setActiveDay] = useState<string | null>(null)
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
        {dashboard ? <h2 className="enterprise-icon-title"><TrendingUp size={21} aria-hidden="true" /> {t(title)}</h2> : <>
          <div>
            <h2>{t(title)}</h2>
            <p className="subtitle">{t("Ticket mới theo ngày")}</p>
          </div>
          <span className="enterprise-tag"><CalendarDays size={15} aria-hidden="true" /> {t("8 ngày gần nhất")}</span>
        </>}
      </div>
      <p className="trend-total"><strong>{loading || chartUnavailable ? '—' : totalLast8Days.toLocaleString('vi-VN')}</strong> {t("ticket tiếp nhận")}</p>

      {loading && (
        <div className="trend-skeleton">
          <p className="sr-only" role="status">{t("Đang tải xu hướng")}</p>
          <span className="motion-skeleton" aria-hidden="true" />
        </div>
      )}
      {chartUnavailable && !loading && <WorkspaceState status={unavailable ? 'error' : undefined} title={noDatedTickets && !unavailable ? t('Chưa có ngày tiếp nhận') : t('Chưa có dữ liệu biểu đồ')} compact />}
      {!chartUnavailable && !loading && missingDates > 0 && <p className="subtitle">{t("Một số ticket chưa có ngày tiếp nhận.")}</p>}
      {!dashboard && !loading && !chartUnavailable && totalLast8Days === 0 && (
        <div className="trend-empty" role="status">
          <ChartNoAxesColumnIncreasing size={24} aria-hidden="true" />
          <strong>{t("Chưa có ticket mới trong 8 ngày qua")}</strong>
          <span>{t("Biểu đồ sẽ hiển thị khi có ticket được tiếp nhận trong khoảng này.")}</span>
        </div>
      )}
      {!loading && !chartUnavailable && (dashboard || totalLast8Days > 0) && (
        <div ref={figure} className="ticket-trend-figure" role="group" aria-label={t("Số ticket trong 8 ngày gần nhất")}>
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
                  aria-label={t(label)}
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
                  {activeDay === day.id && <span className="ticket-trend-tooltip" role="tooltip">{t(label)}</span>}
                </button>
              )
            })}
          </div>
        </div>
      )}
    </section>
  )
})
