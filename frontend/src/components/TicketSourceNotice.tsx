import { useTranslate } from '../preferences/settings'
import { Database } from 'lucide-react'
import { useTickets } from '../context/TicketsProvider'

export default function TicketSourceNotice() {
  const t = useTranslate()
  const { dataSource, loading, ticketLoadFailed } = useTickets()
  if (loading || ticketLoadFailed || dataSource !== 'mock') return null

  return (
    <p className="enterprise-notice source-notice" role="status">
      <Database size={17} aria-hidden="true" />
      <span><strong>{t("Đang xem dữ liệu minh họa.")}</strong> {t("Không tải được dữ liệu trực tiếp từ API ticket.")}</span>
    </p>
  )
}
