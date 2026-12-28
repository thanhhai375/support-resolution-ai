const base = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')
const killSwitchPath = '/api/v1/admin/ai-kill-switch'
const exportPath = '/api/v1/admin/exit-export'

const budgetCounters = [
  'total_calls', 'package_count', 'max_monthly_calls', 'max_monthly_packages',
] as const

export type CopilotBudget = Record<typeof budgetCounters[number], number> & {
  year_month: string
  estimated_cost_vnd: number
  max_monthly_cost_vnd: number
}

export interface AiKillSwitchState {
  enabled: boolean
  reason?: string | null
}

export interface AiKillSwitchUpdate {
  enabled: boolean
  reason: string
}

export interface ExitExportSummary {
  exported_at: string
  standard: string
  cases: number
  knowledge_references: number
  mappings: number
  versions: Record<string, unknown>
  audit_logs: number
}

async function request(path: string, token: string | null, init?: RequestInit) {
  if (!token?.trim()) throw new Error('Bạn cần đăng nhập để thực hiện thao tác này.')
  let response: Response
  try {
    response = await fetch(base + path, {
      ...init,
      cache: 'no-store',
      headers: {
        Authorization: `Bearer ${token}`,
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      },
    })
  } catch {
    throw new Error('Không thể kết nối với máy chủ.')
  }
  if (response.ok) return response
  if (response.status === 401) throw new Error('Phiên đăng nhập không hợp lệ. Vui lòng đăng nhập lại.')
  if (response.status === 403) throw new Error('Bạn không có quyền thực hiện thao tác này.')
  if (path === killSwitchPath && [404, 405, 501, 503].includes(response.status)) {
    throw new Error(`API điều khiển AI hiện không khả dụng (HTTP ${response.status}).`)
  }
  throw new Error(`Máy chủ không thể xử lý yêu cầu (HTTP ${response.status}).`)
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

async function readJson(response: Response): Promise<Record<string, unknown>> {
  const data: unknown = await response.json().catch(() => null)
  if (!isRecord(data)) throw new Error('API không trả về đối tượng JSON hợp lệ.')
  return data
}

function isCount(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0
}

function isCost(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0
}

function isBudget(data: Record<string, unknown>): data is CopilotBudget {
  return typeof data.year_month === 'string' && /^\d{4}-(0[1-9]|1[0-2])$/.test(data.year_month) &&
    budgetCounters.every(key => isCount(data[key])) &&
    isCost(data.estimated_cost_vnd) && isCost(data.max_monthly_cost_vnd)
}

export async function getCopilotBudget(token: string | null, signal?: AbortSignal): Promise<CopilotBudget> {
  const timeout = AbortSignal.timeout(15000)
  const data = await readJson(await request('/api/v1/copilot/budget', token, {
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
  }))
  if (!isBudget(data)) throw new Error('Dữ liệu hạn mức Copilot từ máy chủ không hợp lệ.')
  return data
}

async function readKillSwitch(response: Response): Promise<AiKillSwitchState> {
  const { enabled, reason } = await readJson(response)
  if (typeof enabled !== 'boolean' || (reason != null && typeof reason !== 'string')) {
    throw new Error('Máy chủ chưa xác nhận trạng thái AI hợp lệ.')
  }
  return { enabled, reason }
}

export async function getAiKillSwitch(token: string | null): Promise<AiKillSwitchState> {
  return readKillSwitch(await request(killSwitchPath, token))
}

export async function updateAiKillSwitch(token: string | null, update: AiKillSwitchUpdate): Promise<AiKillSwitchState> {
  const reason = update.reason.trim()
  if (!update.enabled && !reason) throw new Error('Vui lòng nhập lý do tắt AI.')
  const response = await request(killSwitchPath, token, {
    method: 'PATCH',
    body: JSON.stringify({ enabled: update.enabled, reason }),
  })
  return response.status === 204 ? getAiKillSwitch(token) : readKillSwitch(response)
}

export async function getExitExportSummary(token: string | null): Promise<ExitExportSummary> {
  const data = await readJson(await request(`${exportPath}?format=json`, token))
  const { exported_at, standard, cases, knowledge_references, mappings, versions, audit_logs } = data
  if (typeof exported_at !== 'string' || typeof standard !== 'string' || !isRecord(versions) ||
    !Array.isArray(cases) || !Array.isArray(knowledge_references) || !Array.isArray(mappings) || !Array.isArray(audit_logs)) {
    throw new Error('Gói JSON bàn giao không đúng cấu trúc 5 bộ dữ liệu.')
  }
  return {
    exported_at, standard, cases: cases.length, knowledge_references: knowledge_references.length,
    mappings: mappings.length, versions, audit_logs: audit_logs.length,
  }
}

export async function downloadExitExportZip(token: string | null): Promise<void> {
  const response = await request(`${exportPath}?format=zip`, token)
  const blob = await response.blob()
  if (await blob.slice(0, 4).text() !== 'PK\x03\x04') {
    throw new Error('Máy chủ không trả về tệp ZIP bàn giao hợp lệ.')
  }
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = 'songnhat-exit-export.zip'
  document.body.append(link)
  try {
    link.click()
  } finally {
    link.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 30_000)
  }
}
