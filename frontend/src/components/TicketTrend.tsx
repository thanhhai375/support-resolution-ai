import { useSettings, useTranslate } from '../preferences/settings'
import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { Ticket } from '../types/ticket'

import { CalendarDays, ChartNoAxesColumnIncreasing, TrendingUp } from 'lucide-react'
import WorkspaceState from './WorkspaceState'
import { useTickets } from '../context/TicketsProvider'

const vietnamDay = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Ho_Chi_Minh' })
const UTC_DAY = 24 * 60 * 60 * 1000

function getRecentDays(tickets: Ticket[], today: string, range: number) {
  const midnight = Date.parse(today)
  const days = Array.from({ length: range }, (_, index) => {
    const id = new Date(midnight - (range - 1 - index) * UTC_DAY).toISOString().slice(0, 10)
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
  const english = useSettings().language === 'en'
  const locale = english ? 'en-GB' : 'vi-VN'
  const [range, setRange] = useState(8)
  const { tickets } = useTickets()
  const today = vietnamDay.format(Date.now())
  const { days, missingDates } = useMemo(() => getRecentDays(tickets, today, range), [tickets, today, range])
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
  const totalInRange = days.reduce((total, day) => total + day.count, 0)
  const chart = useRef<HTMLDivElement>(null)
  const showChart = !loading && !chartUnavailable && (dashboard || totalInRange > 0)
  useLayoutEffect(() => {
    if (!dashboard && chart.current) chart.current.scrollLeft = chart.current.scrollWidth
  }, [dashboard, range, showChart])
  const active = days.find(day => day.id === activeDay)
  const dateLabel = (day: typeof days[number]) => `${day.label}/${day.id.slice(0, 4)}`
  const dayLabel = (day: typeof days[number]) => `${dateLabel(day)} · ${day.count.toLocaleString(locale)} ${english && day.count !== 1 ? 'tickets' : 'ticket'}`

  return (
    <section className="panel trend-panel">
      <div className="enterprise-section-heading">
        {dashboard ? <h2 className="enterprise-icon-title"><TrendingUp size={21} aria-hidden="true" /> {t(title)}</h2> : <>
          <div>
            <h2>{t(title)}</h2>
            <p className="subtitle">{t("Ticket mới theo ngày")} · {english ? 'Trend chart only' : 'Chỉ áp dụng cho biểu đồ này'}</p>
          </div>
          <label className="analytics-range"><CalendarDays size={16} aria-hidden="true" />
            <select aria-label={english ? 'Trend period' : 'Khoảng thời gian xu hướng'} value={range}
              onChange={event => { setActiveDay(null); setRange(Number(event.target.value)) }}>
              {[8, 14, 30].map(size => <option key={size} value={size}>{english ? `Last ${size} days` : `${size} ngày gần nhất`}</option>)}
            </select>
          </label>
        </>}
      </div>
      {!dashboard && <p className="subtitle analytics-period">{dateLabel(days[0])} – {dateLabel(days[range - 1])} · UTC+7</p>}
      <p className="trend-total"><strong>{loading || chartUnavailable ? '—' : totalInRange.toLocaleString(locale)}</strong> {t("ticket tiếp nhận")}</p>

      {loading && (
        <div className="trend-skeleton">
          <p className="sr-only" role="status">{t("Đang tải xu hướng")}</p>
          <span className="motion-skeleton" aria-hidden="true" />
        </div>
      )}
      {chartUnavailable && !loading && <WorkspaceState status={unavailable ? 'error' : undefined} title={noDatedTickets && !unavailable ? t('Chưa có ngày tiếp nhận') : t('Chưa có dữ liệu biểu đồ')} compact />}
      {!chartUnavailable && !loading && missingDates > 0 && <p className="subtitle">{t("Một số ticket chưa có ngày tiếp nhận.")}</p>}
      {!dashboard && !loading && !chartUnavailable && totalInRange === 0 && (
        <div className="trend-empty" role="status">
          <ChartNoAxesColumnIncreasing size={24} aria-hidden="true" />
          <strong>{english ? `No new tickets in the last ${range} days` : `Chưa có ticket mới trong ${range} ngày qua`}</strong>
          <span>{t("Biểu đồ sẽ hiển thị khi có ticket được tiếp nhận trong khoảng này.")}</span>
        </div>
      )}
      {showChart && (
        <div ref={figure} className="ticket-trend-figure" role="group" aria-label={english ? `Tickets in the last ${range} days` : `Số ticket trong ${range} ngày gần nhất`}>
          {!dashboard && <div className="analytics-trend-readout">
            {active ? <span role="tooltip">{dayLabel(active)}</span>
              : (english ? 'Hover or tap a day for details' : 'Di chuột hoặc chạm vào ngày để xem số liệu')}
          </div>}
          <div className="ticket-trend-axis" aria-hidden="true">
            {ticks.map((tick, index) => <span key={tick} style={{ top: `${index * 25}%` }}>{tick.toLocaleString(locale)}</span>)}
          </div>
          <div ref={chart} className="ticket-trend-chart" style={dashboard ? undefined : { gridTemplateColumns: `repeat(${range}, minmax(42px, 1fr))` }}>
            {days.map(day => {
              const label = dashboard ? t(`${day.label} · ${day.count.toLocaleString('vi-VN')} ticket`) : dayLabel(day)
              return (
                <button
                  type="button"
                  className="ticket-trend-column"
                  key={day.id}
                  aria-label={label}
                  data-active={activeDay === day.id}
                  onPointerEnter={event => { if (event.pointerType === 'mouse') setActiveDay(day.id) }}
                  onPointerLeave={event => {
                    if (event.pointerType === 'mouse' && !event.currentTarget.matches(':focus-visible')) setActiveDay(null)
                  }}
                  onFocus={event => { if (event.currentTarget.matches(':focus-visible')) setActiveDay(day.id) }}
                  onBlur={() => setActiveDay(null)}
                  onClick={event => setActiveDay(current => dashboard && event.detail && current === day.id ? null : day.id)}
                >
                  <span className="ticket-trend-plot" aria-hidden="true">
                    {day.count > 0 && <span className="ticket-trend-bar" style={{ height: `${day.count / scale * 100}%` }}>
                      <b>{day.count.toLocaleString(locale)}</b>
                    </span>}
                  </span>
                  <small aria-hidden="true">{day.label}</small>
                  {dashboard && activeDay === day.id && <span className="ticket-trend-tooltip" role="tooltip">{label}</span>}
                </button>
              )
            })}
          </div>
        </div>
      )}
    </section>
  )
})
