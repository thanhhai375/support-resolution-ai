import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { useAuth } from '../auth/AuthProvider'
import { copilotPackageChanges, isCopilotDemo } from '../services/copilotService'
import { getDashboardKpis, type DashboardKpiResult } from '../services/dashboardKpiService'

type KpiState = DashboardKpiResult | { status: 'loading' | 'error' | 'restricted' | 'demo' }

const DashboardKpisContext = createContext<KpiState>({ status: 'restricted' })

export function DashboardKpisProvider({ children }: { children: ReactNode }) {
  const { token, role } = useAuth()
  const demo = isCopilotDemo(token)
  const adminToken = role === 'ADMIN' && !demo ? token : null
  const [loaded, setLoaded] = useState<{ token: string; result: KpiState } | null>(null)

  useEffect(() => {
    if (!adminToken) return
    const token = adminToken
    let controller: AbortController | undefined

    function reload() {
      controller?.abort()
      const request = new AbortController()
      controller = request
      setLoaded(null)

      async function load() {
        // Skip the discarded effect setup in development Strict Mode.
        if (request.signal.aborted) return
        try {
          const result = await getDashboardKpis(token, request.signal)
          if (!request.signal.aborted) setLoaded({ token, result })
        } catch {
          if (!request.signal.aborted) setLoaded({ token, result: { status: 'error' } })
        }
      }

      queueMicrotask(() => { void load() })
    }

    reload()
    copilotPackageChanges.addEventListener('change', reload)
    return () => {
      controller?.abort()
      copilotPackageChanges.removeEventListener('change', reload)
    }
  }, [adminToken])

  const state: KpiState = adminToken
    ? loaded?.token === adminToken ? loaded.result : { status: 'loading' }
    : { status: demo && role === 'ADMIN' ? 'demo' : 'restricted' }

  return <DashboardKpisContext.Provider value={state}>{children}</DashboardKpisContext.Provider>
}

const statusText = {
  loading: 'Đang tải dữ liệu KPI…',
  error: 'Không tải được dữ liệu KPI.',
  unauthorized: 'Phiên đăng nhập không hợp lệ. Vui lòng đăng nhập lại.',
  forbidden: 'Bạn không có quyền xem dữ liệu KPI.',
  restricted: 'Chỉ Quản trị viên được xem dữ liệu KPI.',
  demo: 'Chưa có dữ liệu KPI trong chế độ minh họa.',
}

const percentFormat = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 })
export const formatKpiRate = (rate: number) => `${percentFormat.format(rate)}%`

export function useDashboardKpis() {
  const state = useContext(DashboardKpisContext)
  if (state.status !== 'ready') {
    const helper = statusText[state.status]
    return { loading: state.status === 'loading', usefulRate: null, escalationRate: null, usefulHelper: helper, escalationHelper: helper }
  }

  const data = state.data
  const total = data.total_packages
  const formatCount = (count: number) => count.toLocaleString('vi-VN')
  const usefulHelper = total > 0
    ? `${formatCount(data.useful_packages)}/${formatCount(total)} gói không ở trạng thái HOLD và không bị từ chối.`
    : 'Chưa có gói Copilot để tính tỷ lệ.'
  const escalationHelper = total > 0
    ? `${formatCount(data.escalated_packages)}/${formatCount(total)} gói có ý định chuyển tuyến, có trạng thái chuyển cấp hoặc liên kết với ticket đã chuyển cấp.`
    : data.total_tickets > 0
      ? `Tính số ticket đã chuyển cấp trên ${formatCount(data.total_tickets)} ticket vì chưa có gói Copilot.`
      : 'Chưa có gói Copilot hoặc ticket để tính tỷ lệ.'

  return {
    loading: false,
    usefulRate: total > 0 ? data.useful_assistance_rate : null,
    escalationRate: total > 0 || data.total_tickets > 0 ? data.escalation_rate : null,
    usefulHelper,
    escalationHelper,
  }
}
