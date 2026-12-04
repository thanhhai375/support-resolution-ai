const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

export interface DashboardKpis {
  useful_assistance_rate: number
  escalation_rate: number
  total_packages: number
  useful_packages: number
  escalated_packages: number
  total_tickets: number
}

export type DashboardKpiResult =
  | { status: 'ready'; data: DashboardKpis }
  | { status: 'unauthorized' | 'forbidden' }

export async function getDashboardKpis(token: string, signal: AbortSignal): Promise<DashboardKpiResult> {
  const response = await fetch(`${API_BASE_URL}/api/v1/admin/dashboard/kpis`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: 'no-store',
    signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]),
  })

  if (response.status === 401) return { status: 'unauthorized' }
  if (response.status === 403) return { status: 'forbidden' }
  if (!response.ok) throw new Error(`Dashboard KPI: HTTP ${response.status}`)

  const data: DashboardKpis = await response.json()
  const rates = [data.useful_assistance_rate, data.escalation_rate]
  const counts = [data.total_packages, data.useful_packages, data.escalated_packages, data.total_tickets]
  if (!rates.every(rate => Number.isFinite(rate) && rate >= 0 && rate <= 100) ||
    !counts.every(count => Number.isSafeInteger(count) && count >= 0) ||
    data.useful_packages > data.total_packages || data.escalated_packages > data.total_packages) {
    throw new Error('Dữ liệu KPI không hợp lệ.')
  }

  return { status: 'ready', data }
}
