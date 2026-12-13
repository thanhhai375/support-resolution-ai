import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { useAuth } from '../auth/AuthProvider'
import { isCopilotDemo } from '../services/copilotService'
import { getDashboardSummary, type DashboardSummaryResult } from '../services/dashboardSummaryService'

type SummaryState = DashboardSummaryResult | { status: 'loading' | 'error' }

const SummaryContext = createContext<{
  state: SummaryState
  retry: () => void
}>({ state: { status: 'unavailable' }, retry: () => undefined })

export function DashboardSummaryProvider({ children }: { children: ReactNode }) {
  const { token } = useAuth()
  const apiToken = isCopilotDemo(token) ? null : token
  const [attempt, setAttempt] = useState(0)
  const [loaded, setLoaded] = useState<{ token: string; attempt: number; result: SummaryState } | null>(null)

  useEffect(() => {
    if (!apiToken) return
    const controller = new AbortController()

    queueMicrotask(async () => {
      if (controller.signal.aborted) return
      try {
        const result = await getDashboardSummary(apiToken, controller.signal)
        if (!controller.signal.aborted) setLoaded({ token: apiToken, attempt, result })
      } catch {
        if (!controller.signal.aborted) setLoaded({ token: apiToken, attempt, result: { status: 'error' } })
      }
    })

    return () => controller.abort()
  }, [apiToken, attempt])

  const state: SummaryState = apiToken
    ? loaded?.token === apiToken && loaded.attempt === attempt ? loaded.result : { status: 'loading' }
    : { status: 'empty' }

  return <SummaryContext.Provider value={{ state, retry: () => setAttempt(current => current + 1) }}>
    {children}
  </SummaryContext.Provider>
}

const summaryMessages = {
  loading: 'Đang tải dữ liệu Batch…',
  empty: 'Chưa có dữ liệu Batch',
  unavailable: 'Chưa có dữ liệu Batch',
  unsupported: 'Chưa hỗ trợ định dạng dữ liệu Batch',
  error: 'Không tải được dữ liệu Batch',
  unauthorized: 'Phiên đăng nhập không hợp lệ. Vui lòng đăng nhập lại.',
  forbidden: 'Bạn không có quyền xem dữ liệu Batch',
}

export function useDashboardSummary() {
  const { state, retry } = useContext(SummaryContext)
  return { status: state.status, batchLabel: summaryMessages[state.status], retry }
}
