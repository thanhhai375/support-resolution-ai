import { readClaims } from '../auth/token'
import { DEMO_AUTH_ENABLED } from '../auth/demo'
import { knowledgeExcerpts, type KnowledgeExcerpt } from '../data/knowledge'
import type { Ticket } from '../types/ticket'

export const outcomeLabels = {
  draft: 'Bản nháp', approved: 'Đã duyệt', exported: 'Đã xuất PDF',
  action_reported: 'Đã báo cáo thực hiện', action_verified: 'Đã xác minh hành động',
  awaiting_customer: 'Chờ khách hàng', customer_confirmed_resolved: 'Khách xác nhận đã xử lý',
  administratively_closed: 'Đóng hành chính', reopened: 'Mở lại',
} as const
export type OutcomeStatus = keyof typeof outcomeLabels
export interface OutcomeEvidence {
  actor?: string
  timestamp?: string
  evidence_source?: string
  note?: string
  history?: Array<Omit<OutcomeEvidence, 'history'> & { outcome_status?: OutcomeStatus }>
}
export interface OutcomeUpdate {
  outcome_status: OutcomeStatus
  actor?: string
  timestamp?: string
  evidence_source?: string
  note?: string
}
interface ManualFallback {
  search_keywords: string[]
  response_template?: string
}

interface ProceduralMetadata {
  is_whitelisted: boolean
  signature_verified: boolean
  snippet_id?: string
  exact_model?: string
  signature_hash?: string
  verified_prerequisites: string[]
  locked_verbatim_text?: string
  verbatim_text_vi?: string
  warnings?: string[]
  editable_boundaries?: {
    allow_edit_intro_outro?: boolean
    allow_edit_procedure_body?: boolean
    allow_edit_warnings?: boolean
  }
}

export type Citation = KnowledgeExcerpt & {
  effectiveDate?: string
  sourceUpdatedAt?: string
  extractedAt?: string
}

export interface CopilotDraft {
  summary?: { reported_symptom?: string; confirmed_observation?: string; outstanding_questions?: string }
  conflicting_references?: Record<string, unknown>[]
  commercial_routing?: Record<string, unknown>
  intended_recipient?: string
  approved_by?: string
  approved_at?: string
  outcome_status?: OutcomeStatus
  outcome_evidence?: OutcomeEvidence
  approval_expires_at?: string | null
  invalidation_reason?: string | null
  is_approval_expired?: boolean
  is_approval_valid?: boolean
  can_export?: boolean
  intent: string
  draft: string
  citations: Citation[]
  approval_status?: 'PENDING' | 'APPROVED' | 'REJECTED'
  status?: 'COMPLETED' | 'HOLD'
  hold_reason?: string
  hold_reason_code?: string
  manual_fallback?: ManualFallback
  procedural_metadata?: ProceduralMetadata
  model_version?: string
  retrieval_latency_ms?: number
  generation_latency_ms?: number
  emergencyRoute?: { queue?: string; task?: string; processId?: string; target?: string; contact?: string; routedAt?: string }
  sourceWarning?: string
  source_versions?: Record<string, string>
  latency_ms?: number
  missing_facts?: string[]
  next_step?: string
  is_hazard_escalated?: boolean
  rejection_reason: string | null
}
export const isCopilotDemo = (token: string | null) => DEMO_AUTH_ENABLED && readClaims(token)?.demo === true
export const copilotPackageChanges = new EventTarget()
const fixtures = new Map<string, CopilotDraft>()
const base = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

function optionalText(value: unknown) {
  return typeof value === 'string' ? value.trim() || undefined : undefined
}

function latency(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : undefined
}

function sourceVersions(value: unknown): Record<string, string> | undefined {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return undefined
  return Object.fromEntries(Object.entries(value).flatMap(([key, raw]) => {
    const version = typeof raw === 'number' && Number.isFinite(raw) ? String(raw) : optionalText(raw)
    return key.trim() && version ? [[key, version]] : []
  }))
}

// The leading snippet_id is system metadata, not an unfilled customer-facing field.
export function findDraftPlaceholders(draft: string, whitelist = false): string[] {
  const content = whitelist ? draft.replace(/^\[snippet_id[ \t]*:[ \t]*[^\s\[\]]+\]\r?\n/i, '') : draft
  const matches = content.match(/\{\{[^{}]*\}\}|\[[^\[\]\r\n]*\]|<[^<>\r\n]*>|\b(?:TODO|TBD)\b/gi) ?? []
  // Ignore only complete internal IDs. Empty tags and template values still block review.
  return [...new Set(matches.filter(token => !/^\[passage_id[ \t]*:[ \t]*(?!(?:TODO|TBD)\b)[a-z0-9][a-z0-9._-]*[ \t]*\]$/i.test(token)))]
}

function requireCompleteDraft(draft: string, whitelist = false) {
  const placeholders = findDraftPlaceholders(draft, whitelist)
  if (placeholders.length) throw new Error('Bản nháp còn placeholder chưa điền: ' + placeholders.join(', '))
}

function verbatimText(value: unknown) {
  return typeof value === 'string' && value.trim() ? value : undefined
}

function textList(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((entry): entry is string => typeof entry === 'string' && Boolean(entry.trim()))
    : []
}

function parseManualFallback(value: unknown): ManualFallback | undefined {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return undefined
  const item = value as Record<string, unknown>
  const search_keywords = textList(item.search_keywords)
  const response_template = verbatimText(item.response_template)
  if (!search_keywords.length && !response_template) return undefined
  return { search_keywords, response_template }
}

function parseProceduralMetadata(value: unknown): ProceduralMetadata | undefined {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return undefined
  const item = value as Record<string, unknown>
  const rawBoundaries = item.editable_boundaries
  const boundaries = rawBoundaries && typeof rawBoundaries === 'object' && !Array.isArray(rawBoundaries)
    ? rawBoundaries as Record<string, unknown> : undefined
  const boundary = (key: string) => typeof boundaries?.[key] === 'boolean' ? boundaries[key] : undefined
  const warnings = textList(item.warnings)
  return {
    is_whitelisted: item.is_whitelisted === true,
    signature_verified: item.signature_verified === true,
    snippet_id: optionalText(item.snippet_id),
    exact_model: optionalText(item.exact_model),
    signature_hash: optionalText(item.signature_hash),
    verified_prerequisites: textList(item.verified_prerequisites),
    locked_verbatim_text: verbatimText(item.locked_verbatim_text),
    verbatim_text_vi: verbatimText(item.verbatim_text_vi),
    warnings: Array.isArray(item.warnings) && item.warnings.length === warnings.length ? warnings : undefined,
    editable_boundaries: boundaries ? {
      allow_edit_intro_outro: boundary('allow_edit_intro_outro'),
      allow_edit_procedure_body: boundary('allow_edit_procedure_body'),
      allow_edit_warnings: boundary('allow_edit_warnings'),
    } : undefined,
  }
}

export function getWhitelistDraft(data: CopilotDraft) {
  if (data.status === 'HOLD') return undefined
  const metadata = data.procedural_metadata
  const header = /^\[snippet_id[ \t]*:[ \t]*([^\s\[\]]+)\]\r?\n/i.exec(data.draft)
  const legacyLock = data.model_version?.endsWith('-whitelist') || (header && !data.model_version)
  const metadataLock = metadata && (metadata.is_whitelisted || metadata.snippet_id || metadata.signature_hash || metadata.signature_verified)
  if (!legacyLock && !metadataLock) return undefined

  const content = data.draft.slice(header?.[0].length ?? 0)
  const verbatim = metadata?.verbatim_text_vi
  const contentMatches = Boolean(verbatim && content.includes(verbatim) &&
    metadata?.warnings?.every(warning => content.includes(warning)))
  const verified = Boolean(metadata?.is_whitelisted && metadata.signature_verified &&
    metadata.snippet_id && metadata.exact_model && /^[0-9a-f]{64}$/i.test(metadata.signature_hash ?? '') &&
    (!header || header[1] === metadata.snippet_id) && contentMatches)
  return { snippetId: metadata?.snippet_id ?? header?.[1], metadata, content, contentMatches, verified }
}

function parseOutcome(value: unknown): OutcomeStatus | undefined {
  return typeof value === 'string' && Object.prototype.hasOwnProperty.call(outcomeLabels, value) ? value as OutcomeStatus : undefined
}
function parseEvidence(value: unknown): OutcomeEvidence | undefined {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return undefined
  const item = value as Record<string, unknown>
  const entry = (raw: Record<string, unknown>) => ({
    actor: optionalText(raw.actor), timestamp: optionalText(raw.timestamp),
    evidence_source: optionalText(raw.evidence_source), note: optionalText(raw.note),
    outcome_status: parseOutcome(raw.outcome_status),
  })
  return { ...entry(item), history: Array.isArray(item.history) ? item.history.filter(v => v && typeof v === 'object' && !Array.isArray(v)).map(entry) : [] }
}
function emergencyRoute(metadata: unknown, flagged = false): CopilotDraft['emergencyRoute'] {
  if (!metadata || typeof metadata !== 'object' || !('emergency_escalation' in metadata)) return
  const route = metadata.emergency_escalation
  if (!route || typeof route !== 'object') return
  const raw = route as Record<string, unknown>
  if (raw.is_hazard_escalated !== true && !(flagged && raw.is_hazard_escalated == null)) return
  const details = {
    queue: optionalText(raw.triage_queue), task: optionalText(raw.service_task_id),
    processId: optionalText(raw.process_instance_id),
    target: optionalText(raw.handoff_target), contact: optionalText(raw.handoff_contact),
    routedAt: optionalText(raw.routed_at),
  }
  return Object.values(details).some(Boolean) ? details : undefined
}

function sourceWarning(item: Record<string, unknown>, citations: KnowledgeExcerpt[]): string | undefined {
  const warning = optionalText(item.superseded_warning)
  const sources = [item.superseded_warnings, item.superseded_sources].flatMap(value =>
    Array.isArray(value) ? value : value ? [value] : [])
  const labels = sources.flatMap(raw => {
    if (typeof raw === 'string') return [raw]
    if (!isRecord(raw)) return []
    const name = optionalText(raw.document_code) ?? optionalText(raw.document_title) ?? optionalText(raw.passage_id)
    const ref = optionalText(raw.supersession_ref) ?? optionalText(raw.replaced_by)
    const replacement = isRecord(raw.replacement) ? raw.replacement : {}
    const location = (code: unknown, rev: unknown, page: unknown) =>
      [code, rev != null && rev !== '' ? 'Rev ' + String(rev).replace(/^Rev[.]? +/i, '') : '', page ? 'p. ' + page : ''].filter(Boolean).join(' · ')
    const label = [location(name, raw.old_revision, raw.old_page_number),
      location(replacement.document_code, replacement.revision, replacement.page_number) || ref].filter(Boolean).join(' → ')
    const message = optionalText(raw.message) ?? optionalText(raw.warning) ?? optionalText(raw.warning_message)
    return [label, message].filter((v): v is string => !!v)
  })
  if (!labels.length) {
    for (const c of citations) {
      if (c.status === 'superseded') labels.push((c.documentCode ?? c.document) + (c.supersessionRef ? ' → ' + c.supersessionRef : ''))
    }
  }
  if (warning || sources.length || labels.length || item.has_superseded_source === true || item.has_superseded_sources === true) {
    return [warning ?? 'Tài liệu đã hết hiệu lực. Hãy kiểm tra bản hiện hành.', ...new Set(labels.filter(label => !warning?.includes(label)))].join(' · ')
  }
  if (citations.some(c => ['withdrawn', 'revoked', 'restricted', 'unapproved', 'draft'].includes(c.status ?? '')) ||
      /revok|withdraw|thu hồi|no longer approved|cannot be exported/i.test(optionalText(item.invalidation_reason) ?? '')) {
    return 'Nguồn đã bị thu hồi hoặc không được phép sử dụng. Hãy kiểm tra quyền và chọn nguồn hợp lệ.'
  }
}

export function approvalBlockReason(data: CopilotDraft, now = Date.now()): string {
  if (data.sourceWarning) return data.sourceWarning
  if (data.invalidation_reason) return safetyMessage(data.invalidation_reason) ?? `Phê duyệt bị vô hiệu hóa: ${data.invalidation_reason}`
  if (data.is_approval_expired || (data.approval_status === 'APPROVED' && data.approval_expires_at && Date.parse(data.approval_expires_at) <= now)) return 'Phê duyệt đã hết hạn sau 1 ngày làm việc. Vui lòng duyệt lại trước khi xuất PDF.'
  if (data.approval_status === 'APPROVED' && data.approval_expires_at && !Number.isFinite(Date.parse(data.approval_expires_at))) return 'Mốc hết hạn phê duyệt từ Backend không hợp lệ. Cần đồng bộ lại trước khi xuất PDF.'
  if (data.approval_status === 'APPROVED' && (data.is_approval_valid === false || data.can_export === false)) return 'Phê duyệt không còn hiệu lực hoặc Backend không cho phép xuất PDF. Cần kiểm tra và duyệt lại.'
  return ''
}
function safetyMessage(value: string): string | undefined {
  if (/SOURCE_VERSION_CHANGED|SOURCE_VERSION_DRIFT|source.{0,30}version.{0,25}(changed|drift|mismatch)|phiên bản nguồn.*(thay đổi|sai lệch)/i.test(value)) return 'Tài liệu nguồn đã thay đổi phiên bản sau khi phê duyệt. Hãy kiểm tra tài liệu hiện hành và yêu cầu thẩm định lại.'
  if (/AI_EMERGENCY_DISABLED|emergency.{0,25}(disabled|kill.switch)|kill.switch/i.test(value)) return 'Công tắc tắt khẩn AI đang bật. Không thể sử dụng đầu ra AI; hãy tra cứu tài liệu thủ công.'
  if (/placeholder|\bTODO\b|\bTBD\b/i.test(value)) return 'Bản nháp còn placeholder chưa điền. Hãy sửa nội dung và phê duyệt lại.'
  if (/APPROVAL_EXPIRED|expir|hết hạn/i.test(value)) return 'Phê duyệt đã hết hạn. Hãy yêu cầu phê duyệt lại trước khi xuất PDF.'
  if (/CONTENT.{0,20}(MISMATCH|CHANGED|DRIFT)|hash.{0,25}(mismatch|changed)|draft.{0,25}(changed|mismatch)|nội dung.*(thay đổi|sai lệch)/i.test(value)) return 'Nội dung bản nháp sai lệch so với bản đã duyệt. Hãy kiểm tra và phê duyệt lại.'
  if (/APPROVAL_(INVALID|REVOKED|WITHDRAWN)|invalidat|revok|withdraw|supersed|no longer approved|cannot be exported|vô hiệu|thu hồi/i.test(value)) return 'Phê duyệt bị vô hiệu hóa hoặc thu hồi. Hãy kiểm tra và yêu cầu phê duyệt lại.'
  return undefined
}

export class CopilotApiError extends Error {
  constructor(public status: number, public detail: string, public code?: string) {
    super(`Copilot API: HTTP ${status}. ${detail}`)
    this.name = 'CopilotApiError'
  }
}

// Keep status and machine-readable code even when FastAPI uses an object in detail.
async function responseError(response: Response, payload?: unknown): Promise<CopilotApiError> {
  const body = (payload ?? await response.json().catch(() => null)) as Record<string, unknown> | null
  const nested = body?.detail && typeof body.detail === 'object' ? body.detail as Record<string, unknown> : undefined
  const error = body?.error && typeof body.error === 'object' ? body.error as Record<string, unknown> : undefined
  const code = optionalText(nested?.code ?? nested?.error_code ?? nested?.reason_code ?? error?.code ?? body?.code ?? body?.error_code ?? body?.reason_code)
  const detail = [body?.invalidation_reason, nested?.invalidation_reason, nested?.message, nested?.detail, nested?.reason, error?.message, body?.detail, body?.message, body?.error]
    .map(optionalText).find(Boolean) ?? code ?? 'Không thể hoàn tất yêu cầu.'
  return new CopilotApiError(response.status, detail, code)
}

export function copilotSafetyDenial(cause: unknown): { message: string; reapproval: boolean } | null {
  if (!(cause instanceof CopilotApiError) || ![409, 403, 503].includes(cause.status)) return null
  const value = [cause.code, cause.detail].filter(Boolean).join(' ')
  const known = safetyMessage(value)
  const message = known ?? (cause.status === 409
    ? 'Phê duyệt hoặc nội dung không còn hợp lệ. Hãy kiểm tra và yêu cầu phê duyệt lại.'
    : cause.status === 403
      ? 'Backend không cho phép thực hiện thao tác. Hãy kiểm tra quyền và hiệu lực phê duyệt.'
      : 'Dịch vụ Copilot đang tạm ngừng. Hãy tra cứu tài liệu thủ công.')
  return { message: `HTTP ${cause.status}${cause.code ? ' · ' + cause.code : ''}: ${message}`,
    reapproval: !/AI_EMERGENCY_DISABLED|emergency|kill.switch/i.test(value) && cause.status === 409 }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value)
}

function parseSummary(raw: unknown): CopilotDraft['summary'] {
  // Approval GET can serialize the three fields as labelled lines instead of a summary object.
  if (typeof raw === 'string') {
    const fields: Record<string, string> = {}
    const sections = raw.split(/^[ \t]*(Triệu chứng|Quan sát|Câu hỏi)[ \t]*:[ \t]*/gim)
    for (let i = 1; i < sections.length; i += 2) {
      fields[sections[i].toLowerCase()] = sections[i + 1].trim()
    }
    raw = {
      reported_symptom: fields['triệu chứng'],
      confirmed_observation: fields['quan sát'],
      outstanding_questions: fields['câu hỏi'],
    }
  }
  if (!isRecord(raw)) return
  const field = (value: unknown) => optionalText(value) ?? (textList(value).join(' • ') || undefined)
  const summary = {
    reported_symptom: field(raw.reported_symptom),
    confirmed_observation: field(raw.confirmed_observation),
    outstanding_questions: field(raw.outstanding_questions),
  }
  return Object.values(summary).some(Boolean) ? summary : undefined
}

function parsePackage(value: unknown, fromApproval = true): CopilotDraft {
  if (!value || typeof value !== 'object') throw new Error('Support Package không hợp lệ.')
  const item = value as Record<string, unknown>
  const status = item.status === 'HOLD' ? 'HOLD' : 'COMPLETED'
  if (typeof item.intent !== 'string' || (status !== 'HOLD' && typeof item.draft !== 'string')) throw new Error('Thiếu intent hoặc draft trong Support Package.')
  const citations = Array.isArray(item.citations) ? item.citations.map((raw, index): Citation => {
    const c = raw as Record<string, unknown>
    if (!c || typeof c.document_title !== 'string' || typeof c.content_snippet !== 'string' || typeof c.page_number !== 'number') throw new Error('Trích dẫn từ Backend không hợp lệ.')
    const section = optionalText(c.section)
    return {
      id: optionalText(c.passage_id) ?? `source-${index + 1}`,
      title: section ?? c.document_title,
      document: c.document_title,
      page: c.page_number,
      content: c.content_snippet,
      productLine: 'Chưa xác định',
      section,
      documentCode: optionalText(c.document_code),
      effectiveDate: optionalText(c.effective_date) ?? optionalText(c.effectiveDate),
      sourceUpdatedAt: optionalText(c.source_updated_at) ?? optionalText(c.sourceUpdatedAt) ?? optionalText(c.updated_at),
      extractedAt: optionalText(c.extracted_at) ?? optionalText(c.extractedAt),
      revision: optionalText(c.revision) ?? optionalText(c.version),
      status: optionalText(c.status)?.toLowerCase(),
      deepLink: optionalText(c.deep_link),
      stableRef: optionalText(c.stable_ref),
      supersessionRef: optionalText(c.supersession_ref),
    }
  }) : []
  const approvalStatus = optionalText(item.approval_status)?.toUpperCase()
  const decision = approvalStatus === 'PENDING' || approvalStatus === 'APPROVED' || approvalStatus === 'REJECTED' ? approvalStatus : undefined
  if (fromApproval && status !== 'HOLD' && !decision) {
    throw new Error('Trạng thái phê duyệt từ Backend không hợp lệ.')
  }
  const fallback = isRecord(item.manual_fallback) ? item.manual_fallback : undefined
  const conflicts = item.conflicting_references ?? fallback?.conflicting_references
  const telemetry = item.telemetry && typeof item.telemetry === 'object' ? item.telemetry as Record<string, unknown> : undefined
  return { sourceWarning: sourceWarning(item, citations), intent: item.intent, draft: typeof item.draft === 'string' ? item.draft : '', citations,
    summary: parseSummary(item.summary) ?? parseSummary(item.case_summary) ?? parseSummary(item.internal_summary),
    conflicting_references: Array.isArray(conflicts) ? conflicts.filter(isRecord) : undefined,
    commercial_routing: isRecord(item.commercial_routing) && Object.keys(item.commercial_routing).length ? item.commercial_routing : undefined,
    intended_recipient: optionalText(item.intended_recipient),
    approved_by: optionalText(item.approved_by),
    approved_at: optionalText(item.approved_at),
    approval_status: decision,
    emergencyRoute: emergencyRoute(item.procedural_metadata, item.is_hazard_escalated === true) ?? emergencyRoute(item, item.is_hazard_escalated === true),
    outcome_status: parseOutcome(item.outcome_status),
    outcome_evidence: parseEvidence(item.outcome_evidence),
    approval_expires_at: optionalText(item.approval_expires_at) ?? null,
    invalidation_reason: optionalText(item.invalidation_reason) ?? null,
    is_approval_expired: typeof item.is_approval_expired === 'boolean' ? item.is_approval_expired : undefined,
    is_approval_valid: typeof item.is_approval_valid === 'boolean' ? item.is_approval_valid : undefined,
    can_export: typeof item.can_export === 'boolean' ? item.can_export : undefined,
    status,
    hold_reason: verbatimText(item.hold_reason),
    hold_reason_code: optionalText(item.hold_reason_code),
    manual_fallback: status === 'HOLD' ? parseManualFallback(item.manual_fallback) : undefined,
    // The approval GET is authoritative for verification and uses the same schema as generate.
    procedural_metadata: status === 'COMPLETED'
      ? parseProceduralMetadata(item.procedural_metadata ?? item.whitelist_verification) : undefined,
    model_version: optionalText(item.model_version),
    retrieval_latency_ms: latency(item.retrieval_latency_ms) ?? latency(telemetry?.retrieval_latency_ms),
    generation_latency_ms: latency(item.generation_latency_ms) ?? latency(telemetry?.generation_latency_ms),
    source_versions: sourceVersions(item.source_versions),
    latency_ms: latency(item.latency_ms) ?? latency(telemetry?.latency_ms),
    rejection_reason: optionalText(item.rejection_reason) ?? null,
    missing_facts: textList(item.missing_facts),
    next_step: verbatimText(item.next_step),
    is_hazard_escalated: item.is_hazard_escalated === true }
}

function mergePackageMetadata(saved: CopilotDraft, previous: CopilotDraft): CopilotDraft {
  const matchingDraft = saved.intent === previous.intent && saved.draft === previous.draft
  const sameCompleted = saved.status === 'COMPLETED' && previous.status === 'COMPLETED' && matchingDraft
  const sameHold = saved.status === 'HOLD' && previous.status === 'HOLD' &&
    saved.intent === previous.intent && (!saved.draft || !previous.draft || matchingDraft) &&
    (!saved.hold_reason || !previous.hold_reason || saved.hold_reason === previous.hold_reason) &&
    (!saved.hold_reason_code || !previous.hold_reason_code || saved.hold_reason_code === previous.hold_reason_code)
  // Only enrich the same package. Never copy approval status or permissions from POST.
  if (sameHold || sameCompleted) {
    saved = {
      ...saved,
      summary: saved.summary ?? previous.summary,
      emergencyRoute: saved.emergencyRoute ?? previous.emergencyRoute,
      conflicting_references: saved.conflicting_references?.length ? saved.conflicting_references : previous.conflicting_references,
      commercial_routing: saved.commercial_routing ?? previous.commercial_routing,
      sourceWarning: [...new Set([saved.sourceWarning, previous.sourceWarning].filter(Boolean))].join(' · ') || undefined,
      citations: saved.citations.map(c => {
        const prior = previous.citations.find(p => p.id === c.id && p.document === c.document &&
          p.page === c.page && p.revision === c.revision)
        return { ...c, effectiveDate: c.effectiveDate ?? prior?.effectiveDate,
          extractedAt: c.extractedAt ?? prior?.extractedAt, sourceUpdatedAt: c.sourceUpdatedAt ?? prior?.sourceUpdatedAt }
      }),
    }
  }
  if (sameHold) {
    const keywords = saved.manual_fallback?.search_keywords
    const fallback = previous.manual_fallback
    return {
      ...saved,
      hold_reason: saved.hold_reason ?? previous.hold_reason,
      hold_reason_code: saved.hold_reason_code ?? previous.hold_reason_code,
      manual_fallback: fallback ? {
        search_keywords: keywords?.length ? keywords : fallback.search_keywords,
        response_template: saved.manual_fallback?.response_template ?? fallback.response_template,
      } : saved.manual_fallback,
      model_version: saved.model_version ?? previous.model_version,
      retrieval_latency_ms: saved.retrieval_latency_ms ?? previous.retrieval_latency_ms,
      generation_latency_ms: saved.generation_latency_ms ?? previous.generation_latency_ms,
      latency_ms: saved.latency_ms ?? previous.latency_ms,
      missing_facts: saved.missing_facts?.length ? saved.missing_facts : previous.missing_facts,
      next_step: saved.next_step ?? previous.next_step,
    }
  }
  if (sameCompleted) {
    return { ...saved, model_version: saved.model_version ?? previous.model_version,
      retrieval_latency_ms: saved.retrieval_latency_ms ?? previous.retrieval_latency_ms,
      generation_latency_ms: saved.generation_latency_ms ?? previous.generation_latency_ms,
      latency_ms: saved.latency_ms ?? previous.latency_ms }
  }
  return saved
}
const pending = new Map<string, Promise<CopilotDraft>>()
async function request(path: string, token: string | null, init?: RequestInit) {
  const response = await fetch(`${base}${path}`, { cache: 'no-store', ...init,
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    signal: init?.signal ?? AbortSignal.timeout(90000) })
  if (!response.ok) {
    throw await responseError(response)
  }
  return response
}
// TicketUpdateSchema accepts the safety flag + required reason and CRITICAL priority.
// This intentionally does not set Ticket.status or invoke any Copilot generation endpoint.
export const manualEscalationReason = 'Nhân viên yêu cầu chuyển cấp khẩn thủ công (không sinh phản hồi AI).'
export async function escalateTicketWithoutCopilot(ticket: Ticket, token: string | null): Promise<CopilotDraft['emergencyRoute']> {
  if (!token || !ticket.backendId || isCopilotDemo(token)) throw new Error('Cần kết nối Backend để chuyển cấp khẩn.')
  const response = await request(`/api/tickets/${encodeURIComponent(ticket.backendId)}`, token, {
    method: 'PATCH',
    body: JSON.stringify({
      is_hazard_escalated: true,
      hazard_reason: manualEscalationReason,
      priority: 'CRITICAL',
    }),
    signal: AbortSignal.timeout(15000),
  })
  const result = await response.json()
  const saved = result?.data ?? result
  if (saved?.id !== ticket.backendId || saved?.is_hazard_escalated !== true || saved?.priority !== 'CRITICAL') {
    throw new Error('Backend chưa xác nhận cờ chuyển cấp khẩn và mức ưu tiên. Vui lòng tải lại ticket để xác minh.')
  }
  return emergencyRoute(saved, true) ?? emergencyRoute(saved.procedural_metadata, true)
}

export async function getCopilotOutcome(ticket: Ticket, token: string | null): Promise<Pick<CopilotDraft, 'outcome_status' | 'outcome_evidence'>> {
  if (!token || !ticket.backendId || isCopilotDemo(token)) throw new Error('Cần kết nối Backend để tải vòng đời đầu ra.')
  const response = await request(`/api/tickets/${encodeURIComponent(ticket.backendId)}/copilot/outcome`, token, { cache: 'no-store' })
  const result = await response.json()
  const status = parseOutcome(result.outcome_status)
  if (!status) throw new Error('Trạng thái đầu ra từ Backend không hợp lệ.')
  return { outcome_status: status, outcome_evidence: parseEvidence(result.outcome_evidence) }
}
export async function updateCopilotOutcome(ticket: Ticket, token: string | null, input: OutcomeUpdate): Promise<void> {
  if (!token || !ticket.backendId || isCopilotDemo(token)) throw new Error('Cần kết nối Backend để ghi nhận kết quả.')
  if (input.outcome_status === 'action_verified' || input.outcome_status === 'action_reported' || input.outcome_status === 'customer_confirmed_resolved') {
    if (!input.actor?.trim() || !input.timestamp || !Number.isFinite(Date.parse(input.timestamp)) || !input.evidence_source?.trim()) throw new Error('Vui lòng nhập đủ người ghi nhận, thời điểm và nguồn chứng cứ.')
  }
  const response = await request(`/api/tickets/${encodeURIComponent(ticket.backendId)}/copilot/outcome`, token, { method: 'PATCH', body: JSON.stringify(input) })
  const result = await response.json()
  if (result.outcome_status !== input.outcome_status) throw new Error('Backend chưa xác nhận trạng thái đầu ra mới.')
  copilotPackageChanges.dispatchEvent(new Event('change'))
}
export async function getCopilot(ticket: Ticket, token: string | null, generate = false): Promise<CopilotDraft | null> {
  if (isCopilotDemo(token)) {
    if (!fixtures.has(ticket.id)) fixtures.set(ticket.id, {
      intent: 'Hỗ trợ kỹ thuật', draft: `Kính gửi ${ticket.customerName},\n\nChúng tôi đã tiếp nhận yêu cầu "${ticket.title}". Vui lòng cung cấp model, serial và mã cảnh báo để bộ phận kỹ thuật kiểm tra.\n\nTrân trọng,\nBộ phận hỗ trợ khách hàng`,
      citations: knowledgeExcerpts.filter(c => c.productLine === (/drive|biến tần/i.test(ticket.device) ? 'Drives' : 'Motors')).slice(0, 2),
      approval_status: 'PENDING', rejection_reason: null,
    })
    return structuredClone(fixtures.get(ticket.id)!)
  }
  if (!token) throw new Error('Bạn cần đăng nhập lại.')
  if (!ticket.backendId) throw new Error('Ticket thiếu UUID từ Backend.')
  const path = `/api/tickets/${encodeURIComponent(ticket.backendId)}/copilot`
  const key = JSON.stringify([token, ticket.backendId])
  const existing = pending.get(key)
  if (existing) return existing

  async function loadApproval(): Promise<CopilotDraft | null> {
    const response = await fetch(`${base}${path}/approval`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: 'no-store',
      signal: AbortSignal.timeout(15000),
    })
    if (response.status === 404) {
      const result = await response.json().catch(() => null)
      // A missing route/proxy error is not proof that the ticket has no package.
      if (result?.detail === `No Copilot approval package found for ticket '${ticket.backendId}'`) return null
      throw await responseError(response, result)
    }
    if (!response.ok) throw await responseError(response)
    return parsePackage(await response.json())
  }
  if (!generate) return loadApproval()

  const body = JSON.stringify({ ticket_description: ticket.description?.trim() || ticket.title, ticket_id: ticket.backendId, product_id: ticket.productId, limit: 3 })
  const task = (async () => {
    // Re-check immediately before POST, including after navigating away and back.
    const saved = await loadApproval()
    if (saved) return saved
    if (ticket.safetyLabel || ['RESOLVED', 'CLOSED', 'AI_SOLVED', 'HAZARD_ESCALATED', 'ESCALATED'].includes(ticket.status)) {
      throw new Error('Ticket đã xử lý, không thể tạo bản nháp.')
    }
    const response = await request(`${path}/generate`, token, { method: 'POST', body })
    const generated = parsePackage(await response.json(), false)
    copilotPackageChanges.dispatchEvent(new Event('change'))
    // POST returns SupportPackageOut, not the persisted approval state.
    const approval = await loadApproval().catch((cause: unknown) => {
      // Keep a safe HOLD visible during transient outages, never swallow access denials.
      if (generated.status === 'HOLD' && cause instanceof CopilotApiError &&
          cause.status === 503 && cause.code !== 'AI_EMERGENCY_DISABLED') return null
      throw cause
    })
    if (generated.status === 'HOLD' && approval?.status !== 'HOLD') return generated
    if (!approval) throw new Error('Backend chưa trả về trạng thái phê duyệt sau khi tạo bản nháp.')
    return { ...mergePackageMetadata(approval, generated), is_hazard_escalated: approval.is_hazard_escalated || generated.is_hazard_escalated }
  })().finally(() => pending.delete(key))
  pending.set(key, task)
  return task
}
export async function reviewCopilot(ticket: Ticket, token: string | null, current: CopilotDraft, action: 'approve' | 'reject', draft: string, reason: string, serverDeniedApproval = false): Promise<CopilotDraft> {
  if (ticket.safetyLabel || ['HAZARD_ESCALATED', 'ESCALATED'].includes(ticket.status)) throw new Error('Ticket đã chuyển cấp khẩn, không thể phê duyệt hoặc từ chối đầu ra AI.')
  if (action === 'approve' && current.sourceWarning) throw new Error(current.sourceWarning)
  if (current.status === 'HOLD') throw new Error('Gói Copilot đang tạm giữ xử lý.')
  if ((current.approval_status !== 'PENDING' && !(action === 'approve' && current.approval_status === 'APPROVED' && (approvalBlockReason(current) || serverDeniedApproval))) || !draft.trim()) {
    throw new Error('Chỉ được xử lý bản nháp đang chờ duyệt và có nội dung.')
  }
  const whitelist = getWhitelistDraft(current)
  if (action === 'approve') requireCompleteDraft(draft, Boolean(whitelist))
  if (whitelist && draft !== current.draft) throw new Error('Nội dung quy trình và cảnh báo bắt buộc phải giữ nguyên từng ký tự.')
  if (whitelist && !whitelist.verified && action === 'approve') throw new Error('Thiếu xác nhận nguồn quy trình Whitelist từ Backend.')
  if (action === 'reject' && !reason.trim()) throw new Error('Vui lòng nhập lý do từ chối.')
  if (isCopilotDemo(token)) {
    const updated: CopilotDraft = { ...current, draft, approval_status: action === 'approve' ? 'APPROVED' : 'REJECTED', rejection_reason: action === 'reject' ? reason : null }
    fixtures.set(ticket.id, updated)
    return structuredClone(updated)
  }
  if (!token || !ticket.backendId) throw new Error('Thiếu phiên đăng nhập hoặc UUID ticket.')
  if (whitelist) {
    const saved = await getCopilot(ticket, token)
    const freshWhitelist = saved && getWhitelistDraft(saved)
    if (!saved || saved.status === 'HOLD' || saved.draft !== current.draft || saved.intent !== current.intent ||
      (saved.model_version && saved.model_version !== current.model_version) ||
      (action === 'approve' && (!freshWhitelist?.verified ||
        freshWhitelist.snippetId !== whitelist.snippetId ||
        freshWhitelist.metadata?.signature_hash !== whitelist.metadata?.signature_hash))) {
      throw new Error('Quy trình từ Backend đã thay đổi. Vui lòng đồng bộ trước khi gửi xét duyệt.')
    }
  }
  if (action === 'reject') {
    const response = await request(`/api/tickets/${encodeURIComponent(ticket.backendId)}/copilot/reject`, token, {
      method: 'PATCH', body: JSON.stringify({ rejection_reason: reason.trim(), draft }),
    })
    const result = await response.json()
    if (result.persisted !== true || result.approval_status !== 'REJECTED') {
      throw new Error('Backend chưa xác nhận lưu trạng thái từ chối. Vui lòng liên hệ đội Backend.')
    }
    copilotPackageChanges.dispatchEvent(new Event('change'))
    const saved = await getCopilot(ticket, token)
    if (!saved || saved.approval_status !== 'REJECTED') throw new Error('Không thể đồng bộ bản từ chối từ Backend.')
    return mergePackageMetadata(saved, current)
  }
  const response = await request(`/api/tickets/${encodeURIComponent(ticket.backendId)}/copilot/approve`, token, { method: 'PATCH', body: JSON.stringify({ draft }) })
  const result = await response.json()
  if (result.persisted !== true || result.approval_status !== 'APPROVED') throw new Error('Backend chưa xác nhận đã lưu bản duyệt.')
  copilotPackageChanges.dispatchEvent(new Event('change'))
  const saved = await getCopilot(ticket, token)
  if (!saved || saved.approval_status !== 'APPROVED') throw new Error('Không thể đồng bộ bản duyệt từ Backend.')
  return mergePackageMetadata({ ...saved,
    intended_recipient: saved.intended_recipient ?? optionalText(result.intended_recipient),
    approved_by: saved.approved_by ?? optionalText(result.approved_by),
    approved_at: saved.approved_at ?? optionalText(result.approved_at),
    source_versions: saved.source_versions ?? sourceVersions(result.source_versions) }, current)
}
export async function exportCopilotPdf(ticket: Ticket, token: string | null, data: CopilotDraft): Promise<void> {
  if (ticket.safetyLabel || ['HAZARD_ESCALATED', 'ESCALATED'].includes(ticket.status)) throw new Error('Ticket đã chuyển cấp khẩn, không thể xuất PDF.')
  if (data?.status === 'HOLD') throw new Error('Gói Copilot đang tạm giữ xử lý.')
  if (!data || data.approval_status !== 'APPROVED' || !data.draft.trim()) {
    throw new Error('Chỉ được xuất bản nháp đã duyệt.')
  }
  requireCompleteDraft(data.draft, Boolean(getWhitelistDraft(data)))
  const blocked = approvalBlockReason(data)
  if (blocked) throw new Error(blocked)
  if (isCopilotDemo(token)) throw new Error('Chế độ demo không có tài liệu PDF thật từ Backend.')
  if (!ticket.backendId || !token) throw new Error('Thiếu phiên đăng nhập hoặc UUID ticket.')
  const response = await request(`/api/tickets/${encodeURIComponent(ticket.backendId)}/copilot/export`, token)
  if (!response.headers.get('content-type')?.toLowerCase().startsWith('application/pdf')) throw new Error('API không trả về tài liệu PDF.')
  const pdf = await response.blob()
  if (!pdf.size || await pdf.slice(0, 5).text() !== '%PDF-') throw new Error('Tệp PDF từ Backend không hợp lệ.')
  const filename = response.headers.get('content-disposition')?.match(/filename="([^"]+)"/i)?.[1]
  const url = URL.createObjectURL(pdf)
  const link = document.createElement('a')
  link.href = url
  link.download = filename && /^[A-Za-z0-9_.-]+\.pdf$/i.test(filename) ? filename : `${ticket.id}.pdf`
  document.body.append(link)
  try { link.click() } finally {
    link.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 30_000)
  }
}

// Existing development-only preview, never used by the real export API flow.
export function printDemoCopilotPdf(ticket: Ticket, token: string | null, data: CopilotDraft): void {
  if (!isCopilotDemo(token) || data.status === 'HOLD' || data.approval_status !== 'APPROVED' || !data.draft.trim()) {
    throw new Error('Không thể in bản nháp demo.')
  }
  requireCompleteDraft(data.draft, Boolean(getWhitelistDraft(data)))
  const id = ticket.id
  const preview = window.open('', '_blank')
  if (!preview) throw new Error('Vui lòng cho phép mở cửa sổ để lưu PDF.')
  preview.opener = null
  preview.document.title = `DEMO - Phản hồi khách hàng - ${id}`
  const style = preview.document.createElement('style')
  style.textContent = '@page{size:A4;margin:20mm}body{font:14px Arial,sans-serif;color:#111}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;line-height:1.6}'
  preview.document.head.append(style)
  const heading = preview.document.createElement('h1')
  heading.textContent = 'Phản hồi khách hàng (DEMO)'
  const meta = preview.document.createElement('p')
  meta.textContent = `Ticket: ${id} — Dữ liệu minh họa, không gửi khách hàng.`
  const content = preview.document.createElement('pre')
  content.textContent = data.draft
  preview.document.body.append(heading, meta, content)
  preview.focus()
  preview.print()
}
