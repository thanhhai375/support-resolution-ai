const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

export type DashboardSummaryResult = {
  status: 'unavailable' | 'empty' | 'unsupported' | 'unauthorized' | 'forbidden'
}

export async function getDashboardSummary(token: string, signal: AbortSignal): Promise<DashboardSummaryResult> {
  const response = await fetch(`${API_BASE_URL}/api/v1/dashboard/summary`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: 'no-store',
    signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]),
  })

  if (response.status === 401) return { status: 'unauthorized' }
  if (response.status === 403) return { status: 'forbidden' }
  if (response.status === 404 || response.status === 501) return { status: 'unavailable' }
  if (response.status === 204) return { status: 'empty' }
  if (!response.ok) throw new Error(`Dashboard Summary: HTTP ${response.status}`)

  const payload: unknown = await response.json()
  if (payload === null) return { status: 'empty' }
  if (typeof payload !== 'object' || Array.isArray(payload)) {
    throw new Error('Dữ liệu Dashboard Summary không hợp lệ.')
  }

  // The backend has no published Summary schema in this checkout.
  return { status: Object.keys(payload).length ? 'unsupported' : 'empty' }
}
