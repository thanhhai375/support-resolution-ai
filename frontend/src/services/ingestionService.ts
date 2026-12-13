export const ingestionFiles = [
  'cases_and_events.csv',
  'customer_product_links.csv',
  'curated_knowledge_passages.csv',
] as const

export type IngestionFile = typeof ingestionFiles[number]
export type ImportType = 'increment' | 'snapshot'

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
  message: string
}

export interface QuarantineEntry {
  batch_id: string
  source_file: IngestionFile
  row_index?: number | null
  source_key?: string | null
  quarantine_reason: string
  quarantined_at: string
  errors: { msg?: string }[]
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

async function request<T>(token: string, path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(`${base}/api/v1/ingestion${path}`, { ...options, headers })
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    const detail = payload?.detail
    const message = Array.isArray(detail) ? detail.map(item => item?.msg).filter(Boolean).join(' · ') : detail
    throw new Error(typeof message === 'string' && message ? message : `Lỗi Ingestion (HTTP ${response.status}).`)
  }
  return response.json() as Promise<T>
}

export const ingestionService = {
  upload(token: string, file: File, importType: ImportType, batchId: string) {
    const body = new FormData()
    body.set('file', file)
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
