export const ingestionFiles = [
  'cases_and_events.csv',
  'customer_product_links.csv',
  'curated_knowledge_passages.csv',
] as const

export type IngestionFile = typeof ingestionFiles[number]
export type ImportType = 'increment' | 'snapshot'

export function normalizeIngestionFileName(name: string): IngestionFile | undefined {
  const canonical = name.replace(/ \([1-9]\d*\)(?=\.csv$)/, '')
  return ingestionFiles.find(file => file === canonical)
}

export interface UploadReport {
  batch_id: string
  source_file: IngestionFile
  import_type: ImportType
  total_rows: number
  accepted: number
  inserted_rows: number
  quarantined: number
  quarantined_rows: number
  db_available: boolean
  reconciliation_ok: boolean
  finished_at?: string | null
  message: string
}

export interface IngestionIssue {
  field?: string
  message?: string
  msg?: string
  type?: string
  code?: string | number
  error_code?: string | number
  loc?: (string | number)[]
}

export interface QuarantineEntry {
  batch_id: string
  source_file: IngestionFile
  row_index?: number | null
  source_key?: string | null
  quarantine_reason: string
  quarantined_at: string
  errors?: (IngestionIssue | string)[] | null
  tombstone_reason?: string | null
  authorized_by?: string | null
}

interface QuarantineStats {
  total_quarantined: number
  by_reason: Record<string, number>
}

export interface TombstoneRequest {
  source_file: IngestionFile
  source_key: string
  reason: string
  authorized_by: string
  batch_id: string
}

export interface TombstoneResult {
  source_file: IngestionFile
  source_key: string
  batch_id: string
  deactivated_rows: number
  db_persisted: boolean
}

const base = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

export class IngestionError extends Error {
  constructor(
    readonly status: number | null,
    readonly issues: IngestionIssue[] = [],
    readonly code?: string | number,
  ) {
    super(status === null ? 'Network error' : `HTTP ${status}`)
  }
}

function issueCode(value: unknown) {
  return typeof value === 'string' || typeof value === 'number' ? value : undefined
}

function parseIssues(detail: unknown): IngestionIssue[] {
  const issues: IngestionIssue[] = []
  for (const item of Array.isArray(detail) ? detail : [detail]) {
    if (typeof item === 'string' && item) issues.push({ message: item })
    else if (item && typeof item === 'object') {
      const message = item.msg ?? item.message ?? item.detail
      issues.push({
        message: typeof message === 'string' ? message : undefined,
        field: typeof item.field === 'string' ? item.field : undefined,
        loc: Array.isArray(item.loc) ? item.loc : undefined,
        type: typeof item.type === 'string' ? item.type : undefined,
        code: issueCode(item.code ?? item.error_code),
      })
    }
  }
  return issues
}

async function request<T>(token: string, path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  headers.set('Authorization', `Bearer ${token}`)
  let response: Response
  try {
    response = await fetch(`${base}/api/v1/ingestion${path}`, { ...options, headers })
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new IngestionError(null)
  }
  const body = await response.text()
  let payload: unknown
  try {
    payload = JSON.parse(body)
  } catch {
    if (response.ok) throw new IngestionError(response.status, [], 'INVALID_RESPONSE')
    payload = body.trim().startsWith('<') ? null : body.trim()
  }
  if (!response.ok) {
    if (payload && typeof payload === 'object' && !Array.isArray(payload)) {
      const data = payload as Record<string, unknown>
      const code = issueCode(data.code ?? data.error_code)
      const detail = data.detail ?? data.message ?? data.error
      throw new IngestionError(response.status, parseIssues(detail), code)
    }
    throw new IngestionError(response.status, parseIssues(payload))
  }
  return payload as T
}

export const ingestionService = {
  async upload(token: string, file: File, importType: ImportType, batchId: string) {
    const name = normalizeIngestionFileName(file.name)
    if (!name) throw new IngestionError(422, [], 'INVALID_FILENAME')
    const body = new FormData()
    body.set('file', file, name)
    body.set('import_type', importType)
    if (batchId) body.set('batch_id', batchId)
    return request<UploadReport>(token, '/upload', { method: 'POST', body })
  },
  stats(token: string, sourceFile: IngestionFile, signal: AbortSignal) {
    const query = new URLSearchParams({ source_file: sourceFile })
    return request<QuarantineStats>(token, `/stats?${query}`, { signal })
  },
  quarantine(token: string, sourceFile: IngestionFile, reason: string, signal: AbortSignal) {
    const query = new URLSearchParams({ source_file: sourceFile })
    // TOMBSTONE is logged by the API but is outside its QuarantineReason query enum.
    if (reason && reason !== 'TOMBSTONE') query.set('reason', reason)
    return request<QuarantineEntry[]>(token, `/quarantine?${query}`, { signal }).then(rows =>
      reason === 'TOMBSTONE' ? rows.filter(row => row.quarantine_reason === reason) : rows,
    )
  },
  tombstone(token: string, data: TombstoneRequest) {
    return request<TombstoneResult>(token, '/tombstone', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    })
  },
}
