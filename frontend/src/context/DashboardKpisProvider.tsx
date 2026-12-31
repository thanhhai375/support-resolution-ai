import { useAuth } from '../auth/AuthProvider'
import { useSettings, useTranslate } from '../preferences/settings'
import { isCopilotDemo } from '../services/copilotService'
import { useDashboardSummary } from './DashboardSummaryProvider'

const statusText = {
  loading: 'Đang tải dữ liệu KPI…',
  error: 'Không tải được dữ liệu KPI.',
  unavailable: 'Không tải được dữ liệu KPI.',
  unsupported: 'Dữ liệu KPI không hợp lệ.',
  empty: 'Chưa có dữ liệu',
  unauthorized: 'Phiên đăng nhập không hợp lệ. Vui lòng đăng nhập lại.',
  forbidden: 'Bạn không có quyền xem dữ liệu KPI.',
}

export function useDashboardKpis() {
  const { status, data } = useDashboardSummary()
  const { token } = useAuth()
  const t = useTranslate()
  const locale = useSettings().language === 'en' ? 'en-GB' : 'vi-VN'
  const kpis = data?.kpis
  const usefulHelper = kpis
    ? `${t('Gói hữu ích')} · ${kpis.useful_packages.toLocaleString(locale)} / ${kpis.total_packages.toLocaleString(locale)}`
    : isCopilotDemo(token)
      ? t('Chưa có dữ liệu KPI trong chế độ minh họa.')
      : t(status === 'success' ? 'Chưa có dữ liệu' : statusText[status])

  return {
    loading: status === 'loading',
    pendingReview: kpis?.pending_review_count,
    usefulRate: kpis == null ? '—' : `${kpis.useful_assistance_rate.toLocaleString(locale)}%`,
    usefulHelper,
  }
}
