import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { useAuth } from '../auth/AuthProvider'
import { getCopilotBudget, type CopilotBudget } from '../services/adminService'
import { copilotPackageChanges, isCopilotDemo } from '../services/copilotService'
import { getDashboardSummary, type DashboardSummaryResult } from '../services/dashboardSummaryService'

type SummaryState = DashboardSummaryResult | { status: 'loading' }
type BudgetState =
  | { status: 'restricted' | 'loading' }
  | { status: 'success'; data: CopilotBudget }
  | { status: 'error'; message: string }

const SummaryContext = createContext<{
  state: SummaryState
  budget: BudgetState
  refresh: () => void
  retry: () => void
  retryBudget: () => void
}>({
  state: { status: 'unavailable' },
  budget: { status: 'restricted' },
  refresh: () => undefined,
  retry: () => undefined,
  retryBudget: () => undefined,
})

export function DashboardSummaryProvider({ children }: { children: ReactNode }) {
  const { token, role } = useAuth()
  const apiToken = isCopilotDemo(token) ? null : token
  const budgetToken = role === 'ADMIN' || role === 'MANAGER' ? apiToken : null
  const [attempt, setAttempt] = useState(0)
  const [budgetAttempt, setBudgetAttempt] = useState(0)
  const retry = useCallback(() => setAttempt(current => current + 1), [])
  const retryBudget = useCallback(() => setBudgetAttempt(current => current + 1), [])
  const refresh = useCallback(() => {
    retry()
    retryBudget()
  }, [retry, retryBudget])
  const [loaded, setLoaded] = useState<{ token: string; attempt: number; result: SummaryState } | null>(null)
  const [loadedBudget, setLoadedBudget] = useState<{ token: string; attempt: number; result: BudgetState } | null>(null)

  useEffect(() => {
    if (!apiToken) return
    copilotPackageChanges.addEventListener('change', refresh)
    return () => copilotPackageChanges.removeEventListener('change', refresh)
  }, [apiToken, refresh])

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

  useEffect(() => {
    if (!budgetToken) return
    const controller = new AbortController()
    const { signal } = controller
    queueMicrotask(async () => {
      if (signal.aborted) return
      let result: BudgetState
      try {
        result = { status: 'success', data: await getCopilotBudget(budgetToken, signal) }
      } catch (cause) {
        result = { status: 'error', message: cause instanceof Error ? cause.message : 'Không tải được hạn mức' }
      }
      if (!signal.aborted) setLoadedBudget({ token: budgetToken, attempt: budgetAttempt, result })
    })
    return () => controller.abort()
  }, [budgetToken, budgetAttempt])

  const state: SummaryState = apiToken
    ? loaded?.token === apiToken && loaded.attempt === attempt ? loaded.result : { status: 'loading' }
    : { status: 'empty' }

  const budget: BudgetState = !budgetToken ? { status: 'restricted' }
    : loadedBudget?.token === budgetToken && loadedBudget.attempt === budgetAttempt
      ? loadedBudget.result : { status: 'loading' }

  return <SummaryContext.Provider value={{ state, budget, refresh, retry, retryBudget }}>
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
  const { state, budget, refresh, retry, retryBudget } = useContext(SummaryContext)
  const data = state.status === 'success' ? state.data : null
  const health = data?.operations_health
  const latestBatchAt = health?.latest_batch_at
  const batchStatus = state.status !== 'success' ? state.status
    : !latestBatchAt ? 'empty'
    : health?.batch_freshness_ok ? 'fresh' : 'stale'
  const batchLabel = latestBatchAt
    ? new Date(latestBatchAt).toLocaleString('vi-VN', { dateStyle: 'short', timeStyle: 'short' })
    : summaryMessages[state.status === 'success' ? 'empty' : state.status]

  return { status: state.status, data, batchStatus, batchLabel, budget, refresh, retry, retryBudget } as const
}
