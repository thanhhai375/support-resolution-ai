const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

const kpiKeys = [
  'open_tickets', 'new_in_latest_batch', 'pending_review_count', 'expiring_within_24h_count',
  'hazard_escalated_count', 'hold_count', 'useful_assistance_rate', 'useful_packages',
  'total_packages', 'escalation_rate',
] as const

export const outcomeStatuses = [
  'draft', 'approved', 'exported', 'action_reported', 'action_verified', 'awaiting_customer',
  'customer_confirmed_resolved', 'administratively_closed', 'reopened',
] as const

const controlStatuses = ['HAZARD_ESCALATED', 'EXPIRING_SOON', 'PENDING_REVIEW', 'HOLD'] as const

export type PriorityQueueItem = {
  ticket_id: string
  ticket_number: string
  subject: string
  customer_name: string | null
  product_code: string | null
  control_status: typeof controlStatuses[number]
  approval_expires_at: string | null
  priority: string
}

const healthCounters = [
  'last_batch_accepted', 'last_batch_quarantined', 'active_approved_passages',
  'passage_cap', 'active_revocations',
] as const

const nullableMetrics = [
  'monthly_packages_used', 'monthly_package_cap', 'monthly_calls_used', 'monthly_call_cap',
  'monthly_cost_vnd', 'monthly_cost_cap_vnd', 'p95_latency_ms',
] as const

export type OperationsHealth = Record<typeof healthCounters[number], number> &
  Record<typeof nullableMetrics[number], number | null> & {
    latest_batch_at: string | null
    batch_freshness_ok: boolean
    ai_generation_enabled: boolean | null
  }

export type DashboardSummary = {
  kpis: Record<typeof kpiKeys[number], number>
  priority_queue: PriorityQueueItem[]
  outcome_lifecycle: Record<typeof outcomeStatuses[number], number>
  operations_health: OperationsHealth
}

export type DashboardSummaryResult =
  | { status: 'success'; data: DashboardSummary }
  | { status: 'unavailable' | 'empty' | 'unsupported' | 'unauthorized' | 'forbidden' | 'error' }

function isObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function isNullableDate(value: unknown) {
  return value === null || (typeof value === 'string' && Number.isFinite(Date.parse(value)))
}

function isQueueItem(item: unknown): item is PriorityQueueItem {
  return isObject(item)
    && typeof item.ticket_id === 'string'
    && typeof item.ticket_number === 'string'
    && typeof item.subject === 'string'
    && typeof item.priority === 'string'
    && (item.customer_name === null || typeof item.customer_name === 'string')
    && (item.product_code === null || typeof item.product_code === 'string')
    && controlStatuses.some(status => status === item.control_status)
    && isNullableDate(item.approval_expires_at)
}

function isSummary(value: Record<string, unknown>): value is DashboardSummary {
  const { kpis, priority_queue, outcome_lifecycle, operations_health: health } = value
  return isObject(kpis) && kpiKeys.every(key => Number.isFinite(kpis[key]))
    && Array.isArray(priority_queue) && priority_queue.every(isQueueItem)
    && isObject(outcome_lifecycle) && outcomeStatuses.every(key => Number.isFinite(outcome_lifecycle[key]))
    && isObject(health) && healthCounters.every(key => Number.isFinite(health[key]))
    && nullableMetrics.every(key => health[key] === null || Number.isFinite(health[key]))
    && isNullableDate(health.latest_batch_at)
    && typeof health.batch_freshness_ok === 'boolean'
    && (health.ai_generation_enabled === null || typeof health.ai_generation_enabled === 'boolean')
}

export async function getDashboardSummary(token: string, signal: AbortSignal): Promise<DashboardSummaryResult> {
  const response = await fetch(`${API_BASE_URL}/api/v1/dashboard/summary`, {
    method: 'GET',
    headers: { Authorization: `Bearer ${token}` },
    cache: 'no-store',
    signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]),
  })

  if (response.status === 401) return { status: 'unauthorized' }
  if (response.status === 403) return { status: 'forbidden' }
  if (response.status === 404 || response.status === 501) return { status: 'unavailable' }
  if (response.status === 204) return { status: 'empty' }
  if (!response.ok) return { status: 'error' }

  const body = await response.text()
  if (!body.trim()) return { status: 'empty' }
  const payload: unknown = JSON.parse(body)
  if (payload === null || (isObject(payload) && !Object.keys(payload).length)) return { status: 'empty' }
  if (!isObject(payload) || !isSummary(payload)) return { status: 'unsupported' }
  return { status: 'success', data: payload }
}
