import { useSettings, useTranslate } from '../preferences/settings'
import { ArrowRight, ArrowUpRight, BookOpen, Check, CircleCheck, CircleHelp, ClipboardList, Copy, Download, FileText, Info, LoaderCircle, Lock, PauseCircle, Pencil, ShieldAlert, ShieldCheck, Sparkles } from 'lucide-react'
import { Link } from 'react-router-dom'
import { createDemoToken, DEMO_EMAIL, DEMO_PASSWORD } from '../auth/demo'
import type { UserRole } from '../auth/token'
import { useEffect, useId, useRef, useState } from 'react'
import type { Ticket } from '../types/ticket'
import { useAuth } from '../auth/AuthProvider'
import { approvalBlockReason, copilotSafetyDenial, findDraftPlaceholders, outcomeLabels, getCopilotOutcome, updateCopilotOutcome, exportCopilotPdf, getCopilot, getWhitelistDraft, isCopilotDemo, printDemoCopilotPdf, reviewCopilot, type Citation, type CopilotDraft, type OutcomeStatus } from '../services/copilotService'
import SourceViewer, { displayReference, DocumentVersion, DocumentVersionLabel } from './SourceViewer'
import WorkspaceState from './WorkspaceState'
import { isOutdatedSource } from '../data/knowledge'
import './ReviewApprovalPanel.css'

const intentLabels: Record<string, string> = {
  DOCUMENT_REQUEST: 'Yêu cầu tài liệu',
  SERVICE_PROGRESS: 'Tiến độ dịch vụ',
  TECHNICAL_ESCALATION: 'Chuyển tuyến kỹ thuật',
}

const rejectionCategories = ['Sai model/áp dụng', 'Thiếu điều kiện tiên quyết', 'Nguồn hết hiệu lực', 'Nội dung nguy hiểm', 'Ngôn từ chưa phù hợp', 'Khác'] as const

function SafetyBanner({ message }: { message: string }) {
  const t = useTranslate()
  const english = useSettings().language === 'en'
  const notice = english ? message
    .replace(/Tài liệu đã hết hiệu lực\. Hãy kiểm tra bản hiện hành\./g, 'This source is outdated. Check the current version.')
    .replace('Nguồn đã bị thu hồi hoặc không được phép sử dụng. Hãy kiểm tra quyền và chọn nguồn hợp lệ.',
      'The source was revoked or is unavailable. Check access and select a valid source.') : message
  return <div role="alert" className="enterprise-notice is-error">
    <ShieldAlert size={20} aria-hidden="true" />
    <div style={{ display: 'grid', gap: 8, minWidth: 0, overflowWrap: 'anywhere' }}>
      <strong>{t(notice)}</strong>
      <Link className="secondary-button copilot-kb-link" to="/knowledge-base"><BookOpen size={16} aria-hidden="true" /> {t("Mở Kho tri thức tra cứu thủ công")}</Link>
    </div>
  </div>
}

function ModelVersion({ value }: { value?: string }) {
  const english = useSettings().language === 'en'
  const t = useTranslate()
  return <div><dt>{english ? 'AI model version' : 'Phiên bản mô hình AI'}</dt><dd>{value?.trim() || t('Chưa xác định')}</dd></div>
}

function formatTime(value: string, english: boolean) {
  const date = new Date(value)
  return Number.isFinite(date.getTime())
    ? date.toLocaleString(english ? 'en-GB' : 'vi-VN', { dateStyle: 'medium', timeStyle: 'short' })
    : value
}

const fieldNames: Record<string, [string, string]> = {
  document_code: ['Mã tài liệu', 'Document code'], document_title: ['Tên tài liệu', 'Document title'],
  policy_code: ['Mã chính sách', 'Policy code'], triggered: ['Đã kích hoạt', 'Triggered'],
  categories: ['Nhóm yêu cầu', 'Categories'], has_approved_decision: ['Đã có quyết định phê duyệt', 'Approved decision available'],
  routed_to: ['Chuyển đến', 'Routed to'], routed_owners: ['Các bên tiếp nhận', 'Receiving teams'],
  routing_status: ['Trạng thái định tuyến', 'Routing status'], routing_reason: ['Lý do định tuyến', 'Routing reason'],
  required_documents: ['Chứng từ cần bổ sung', 'Required documents'], stable_ref: ['Tham chiếu tra cứu', 'Reference'],
  revision: ['Lần sửa đổi', 'Revision'], version: ['Phiên bản', 'Version'], section: ['Mục', 'Section'],
  page_number: ['Trang', 'Page'], effective_date: ['Ngày hiệu lực', 'Effective date'],
  passage_id: ['Mã đoạn trích', 'Passage ID'], content_snippet: ['Trích đoạn', 'Excerpt'],
  reason: ['Lý do', 'Reason'], status: ['Trạng thái', 'Status'], owner: ['Phụ trách', 'Owner'],
  route_to: ['Chuyển đến', 'Route to'], target: ['Đầu mối', 'Target'], queue: ['Hàng đợi', 'Queue'],
  authority: ['Thẩm quyền', 'Authority'], required_role: ['Vai trò yêu cầu', 'Required role'],
  message: ['Thông báo', 'Message'], requires_approval: ['Cần phê duyệt', 'Approval required'],
}

// The API allows nested attributes in commercial routing and conflicting references.
function DetailValue({ value, english }: { value: unknown; english: boolean }) {
  if (Array.isArray(value)) return <ul>{value.map((v, i) => <li key={i}><DetailValue value={v} english={english} /></li>)}</ul>
  if (value && typeof value === 'object') return <dl className="copilot-detail-meta">
    {Object.entries(value).filter(([key, v]) => v != null && v !== '' &&
      !(key === 'version' && 'revision' in value && v === value.revision)).map(([key, v]) =>
      <div key={key}><dt>{fieldNames[key]?.[english ? 1 : 0] ?? key.replace(/_/g, ' ')}</dt>
        <dd><DetailValue value={key === 'stable_ref' && typeof v === 'string' ? displayReference(v) : v} english={english} /></dd></div>)}
  </dl>
  if (typeof value === 'boolean') return <>{english ? (value ? 'Yes' : 'No') : (value ? 'Có' : 'Không')}</>
  return <>{String(value ?? '')}</>
}

function ReviewFacts({ data }: { data: CopilotDraft }) {
  const english = useSettings().language === 'en'
  const { summary, conflicting_references: conflicts, commercial_routing: routing } = data
  const missing = english ? 'Not provided' : 'Chưa cung cấp'
  return <>
    {summary && <section className="copilot-detail-card">
      <h3>{english ? 'Case summary' : 'Tóm tắt sự cố'}</h3>
      <dl className="copilot-detail-meta">
        <div><dt>{english ? 'Reported symptom' : 'Triệu chứng báo cáo'}</dt><dd>{summary.reported_symptom ?? missing}</dd></div>
        <div><dt>{english ? 'Confirmed observation' : 'Quan sát đã xác nhận'}</dt><dd>{summary.confirmed_observation ?? missing}</dd></div>
        <div><dt>{english ? 'Open questions' : 'Câu hỏi còn mở'}</dt><dd>{summary.outstanding_questions ?? missing}</dd></div>
      </dl>
    </section>}
    {!!conflicts?.length && <section className="copilot-detail-card">
      <h3>{english ? 'Conflicting references' : 'Nguồn xung đột'}</h3>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 16rem), 1fr))', gap: 12 }}>
        {conflicts.map((ref, i) => <div key={i} style={{ overflowWrap: 'anywhere' }}>
          <strong>{english ? 'Source' : 'Nguồn'} {i + 1}</strong>
          <DetailValue value={ref} english={english} />
        </div>)}
      </div>
    </section>}
    {routing && Object.keys(routing).length > 0 && <section className="copilot-detail-card">
      <h3>{english ? 'Commercial routing' : 'Định tuyến thương mại'}</h3>
      <DetailValue value={routing} english={english} />
    </section>}
    {(data.approval_status === 'APPROVED' || data.intended_recipient || data.approved_by || data.approved_at) &&
      <section className="copilot-detail-card">
        <h3>{english ? 'Approval details' : 'Thông tin phê duyệt'}</h3>
        <dl className="copilot-detail-meta">
          <div><dt>{english ? 'Intended recipient' : 'Người nhận dự kiến'}</dt><dd>{data.intended_recipient ?? missing}</dd></div>
          <div><dt>{english ? 'Approved by' : 'Người duyệt'}</dt><dd>{data.approved_by ?? missing}</dd></div>
          <div><dt>{english ? 'Approved at' : 'Thời điểm duyệt'}</dt><dd>{data.approved_at ? formatTime(data.approved_at, english) : missing}</dd></div>
        </dl>
      </section>}
  </>
}

function TechnicalMetadata({ data }: { data: CopilotDraft }) {
  const t = useTranslate()
  // Collapse passage and document aliases only when their locked versions agree.
  const versions = new Set(Object.entries(data.source_versions ?? {}).map(([key, version]) => {
    const citation = data.citations.find(item => item.id === key)
    return (citation?.documentCode ?? citation?.document ?? key) + ': ' + version
  }))
  const documents = new Map(data.citations.map(item => [JSON.stringify([item.documentCode, item.document, item.revision]), item]))
  const displayLatency = (value?: number) => value === undefined ? t('Backend chưa cung cấp') : `${value.toLocaleString('vi-VN')} ms`
  return <section className="copilot-detail-card" aria-labelledby="copilot-technical-title">
    <details className="copilot-technical" open>
    <summary><h3 id="copilot-technical-title">{t("Thông tin kỹ thuật")}</h3></summary>
    <dl className="copilot-detail-meta">
      <div><dt>{t("Thời gian truy xuất")}</dt><dd>{displayLatency(data.retrieval_latency_ms)}</dd></div>
      <div><dt>{t("Thời gian sinh")}</dt><dd>{displayLatency(data.generation_latency_ms)}</dd></div>
      {data.latency_ms !== undefined && (data.retrieval_latency_ms === undefined || data.generation_latency_ms === undefined) && <div><dt>{t("Tổng thời gian (API hiện tại)")}</dt><dd>{displayLatency(data.latency_ms)}</dd></div>}
      <div><dt>{t("Phiên bản nguồn đã khóa")}</dt><dd>{versions.size
        ? <ul>{Array.from(versions, label => <li key={label}>{label}</li>)}</ul>
        : data.source_versions ? t('Chưa xác định') : t('Backend chưa cung cấp')}</dd></div>
      {data.status !== 'HOLD' && data.model_version && <ModelVersion value={data.model_version} />}
    </dl>
    {data.citations.length > 0 && <div><strong><DocumentVersionLabel /></strong>
      <ul>{Array.from(documents, ([key, item]) => <li key={key}>{item.document}: <DocumentVersion value={item.revision} /></li>)}</ul>
    </div>}
    </details>
  </section>
}

function HoldEmpty({ children }: { children: string }) {
  return <span className="copilot-hold-empty"><Info size={16} aria-hidden="true" /> <span>{children}</span></span>
}

function HoldDetails({ data }: { data: CopilotDraft }) {
  const t = useTranslate()
  const facts = data.missing_facts ?? []
  const keywords = data.manual_fallback?.search_keywords ?? []
  // Kho tri thức tìm theo một cụm từ. Ưu tiên từ khóa có dạng mã thiết bị hoặc mã lỗi.
  const search = keywords.find(keyword => /[a-z].*\d|\d.*[a-z]/i.test(keyword)) ?? keywords[0]
  const template = data.manual_fallback?.response_template
  return <section className="copilot-detail-card copilot-hold" aria-labelledby="copilot-hold-title">
    <div className="copilot-hold-alert" role="alert">
      <header className="copilot-detail-header">
        <span className="enterprise-icon copilot-detail-icon copilot-hold-icon"><PauseCircle size={22} aria-hidden="true" /></span>
        <h3 id="copilot-hold-title">{t("TẠM GIỮ XỬ LÝ — HOLD")}</h3>
      </header>
      <section className="copilot-detail-section" aria-labelledby="copilot-hold-reason">
        <h4 id="copilot-hold-reason">{t("Lý do tạm giữ")}</h4>
        {data.hold_reason
          ? <p className="copilot-verbatim">{data.hold_reason}</p>
          : <HoldEmpty>{t("Backend chưa cung cấp lý do tạm giữ.")}</HoldEmpty>}
        <dl className="copilot-detail-meta">
          <div><dt>{t("Mã lý do")}</dt><dd>{data.hold_reason_code ? <code>{data.hold_reason_code}</code> : <HoldEmpty>{t("Backend chưa cung cấp")}</HoldEmpty>}</dd></div>
          <ModelVersion value={data.model_version} />
        </dl>
      </section>
    </div>
    <section className="copilot-hold-card" aria-labelledby="copilot-hold-facts">
      <div className="copilot-hold-row">
        <h4 id="copilot-hold-facts" className="enterprise-icon-title"><ClipboardList size={18} aria-hidden="true" /> {t("Thông tin còn thiếu")}</h4>
        {facts.length > 0 && <span className="copilot-detail-badge">{facts.length} {t("mục")}</span>}
      </div>
      {facts.length > 0
        ? <ul className="copilot-hold-facts" role="list">{facts.map((fact, index) => <li key={index}>
          <CircleHelp size={16} aria-hidden="true" /> <span>{fact}</span>
        </li>)}</ul>
        : <HoldEmpty>{t("Backend chưa nêu thông tin cần bổ sung.")}</HoldEmpty>}
    </section>
    <section className="copilot-hold-card" aria-labelledby="copilot-hold-next">
      <h4 id="copilot-hold-next" className="enterprise-icon-title"><ArrowRight size={18} aria-hidden="true" /> {t("Hướng dẫn xử lý")}</h4>
      {data.next_step
        ? <p className="copilot-verbatim">{data.next_step}</p>
        : <HoldEmpty>{t("Backend chưa cung cấp bước tiếp theo.")}</HoldEmpty>}
    </section>
    <section className="copilot-hold-card copilot-manual-fallback" aria-labelledby="copilot-manual-title">
      <header className="copilot-detail-header">
        <span className="enterprise-icon copilot-detail-icon"><BookOpen size={22} aria-hidden="true" /></span>
        <div>
          <h4 id="copilot-manual-title">{t("Tra cứu tài liệu thủ công")}</h4>
          <p className="copilot-detail-subtitle">Manual Fallback · SUP-08</p>
        </div>
      </header>
      {keywords.length > 0 || template ? <>
        <section className="copilot-detail-section" aria-labelledby="copilot-hold-keywords">
          <h5 id="copilot-hold-keywords">{t("Từ khóa tra cứu")}</h5>
          {keywords.length > 0
            ? <ul className="copilot-keywords" role="list">{keywords.map((keyword, index) => <li key={index}>{keyword}</li>)}</ul>
            : <HoldEmpty>{t("Backend chưa cung cấp từ khóa tra cứu.")}</HoldEmpty>}
        </section>
        <section className="copilot-detail-section" aria-labelledby="copilot-hold-template">
          <div className="copilot-hold-row">
            <h5 id="copilot-hold-template">{t("Mẫu phản hồi thủ công")}</h5>
            {template && <span className="copilot-detail-badge"><Lock size={14} aria-hidden="true" /> {t("Chỉ đọc")}</span>}
          </div>
          {template
            ? <pre className="copilot-verbatim copilot-detail-text">{template}</pre>
            : <HoldEmpty>{t("Backend chưa cung cấp mẫu phản hồi thủ công.")}</HoldEmpty>}
        </section>
      </> : <HoldEmpty>{t("Backend chưa cung cấp từ khóa tra cứu và mẫu phản hồi thủ công.")}</HoldEmpty>}
      <Link className="primary-button copilot-kb-link" to={`/knowledge-base?search=${encodeURIComponent(search ?? '')}`}>
        <BookOpen size={18} aria-hidden="true" />
        <span>{t("Mở Kho tri thức tra cứu thủ công")}</span>
        <ArrowRight size={18} aria-hidden="true" />
      </Link>
    </section>
    <p className="copilot-hold-lock"><Lock size={17} aria-hidden="true" /> <span>{t("Phê duyệt và xuất PDF đang bị khóa.")}</span></p>
  </section>
}

function ProcedureContent({ text }: { text: string }) {
  const steps = Array.from(text.matchAll(/(?<!\S)Bước (\d+):(?=\s)/gu), match => ({
    label: match[0], number: Number(match[1]), start: match.index,
  }))
  // The renderer can put consecutive step labels on the same line. Preserve free-form text as a block.
  if (!steps.length || text.slice(0, steps[0].start).trim() || steps.some((step, index) => step.number !== index + 1)) {
    return <pre className="copilot-verbatim copilot-detail-text">{text}</pre>
  }
  return <ol className="copilot-procedure-steps" role="list">
    {steps.map((step, index) => <li key={step.start}>
      <span className="copilot-step-label">{index === 0 && text.slice(0, step.start)}{step.label}</span>
      <span className="copilot-verbatim">{text.slice(step.start + step.label.length, steps[index + 1]?.start)}</span>
    </li>)}
  </ol>
}

function WhitelistSignature({ hash }: { hash: string }) {
  const t = useTranslate()
  const tooltipId = useId()
  const [copyMessage, setCopyMessage] = useState('')
  const [tooltipDismissed, setTooltipDismissed] = useState(false)
  const displayHash = hash.length > 18 ? `${hash.slice(0, 10)}…${hash.slice(-8)}` : hash

  async function copyHash() {
    try {
      await navigator.clipboard.writeText(hash)
      setCopyMessage('Đã sao chép mã SHA-256.')
    } catch {
      setCopyMessage('Không sao chép được mã SHA-256.')
    }
  }

  return <div className="copilot-whitelist-signature">
    <dt>{t("Mã băm SHA-256")}</dt>
    <dd>
      <div className="copilot-whitelist-hash" data-tooltip-dismissed={tooltipDismissed} onMouseLeave={() => setTooltipDismissed(false)}>
        <code>{displayHash}</code>
        <button type="button" className="copilot-whitelist-copy" aria-label={t("Sao chép mã SHA-256")} aria-describedby={tooltipId}
          onClick={() => void copyHash()} onBlur={() => setTooltipDismissed(false)}
          onKeyDown={event => { if (event.key === 'Escape') setTooltipDismissed(true) }}>
          <Copy size={16} aria-hidden="true" /> <span>{t("Sao chép")}</span>
        </button>
        <code id={tooltipId} className="copilot-whitelist-tooltip" role="tooltip">{hash}</code>
      </div>
      <p className="copilot-whitelist-copy-message" aria-live="polite">{t(copyMessage)}</p>
    </dd>
  </div>
}

function WhitelistDetails({ whitelist }: { whitelist: NonNullable<ReturnType<typeof getWhitelistDraft>> }) {
  const t = useTranslate()
  // Split presentation only. Review continues to send the original draft.
  const { content: text, metadata } = whitelist
  const body = metadata?.verbatim_text_vi
  const firstWarning = metadata?.warnings?.[0]
  const warningOffset = whitelist.contentMatches && body && firstWarning
    ? text.indexOf(firstWarning, text.indexOf(body) + body.length) : -1
  const warningStart = warningOffset < 0 ? text.search(/^[ \t]*CẢNH BÁO:/m) : warningOffset
  const procedure = warningStart < 0 ? text : text.slice(0, warningStart)
  const warning = warningStart < 0 ? undefined : text.slice(warningStart)
  const prerequisites = metadata?.verified_prerequisites ?? []
  const PrerequisiteIcon = whitelist.verified ? CircleCheck : Info
  const boundaries = metadata?.editable_boundaries
  const editScope = [
    { label: 'Mở đầu và kết thúc', allowed: boundaries?.allow_edit_intro_outro },
    { label: 'Nội dung quy trình', allowed: boundaries?.allow_edit_procedure_body },
    { label: 'Cảnh báo bắt buộc', allowed: boundaries?.allow_edit_warnings },
  ].filter(({ allowed }) => allowed !== undefined)
  return <section className="copilot-detail-card copilot-whitelist" aria-labelledby="copilot-whitelist-title">
    <header className="copilot-detail-header">
      <span className="enterprise-icon copilot-detail-icon"><ShieldCheck size={22} aria-hidden="true" /></span>
      <div>
        <h3 id="copilot-whitelist-title">{t("Quy trình kỹ thuật chuẩn")}</h3>
        <p className="copilot-detail-subtitle">SongNhat · SUP-05 Whitelist</p>
      </div>
    </header>
    <div className="copilot-detail-badges">
      <span className={`copilot-detail-badge ${whitelist.verified ? 'is-verified' : 'is-unverified'}`}>
        {whitelist.verified && <Check size={14} aria-hidden="true" />}
        {whitelist.verified ? t('Đã xác minh') : t('Chưa xác minh')}
      </span>
      <span className="copilot-detail-badge copilot-whitelist-protected"><Lock size={14} aria-hidden="true" /> {t("Được bảo vệ")}</span>
    </div>
    {(whitelist.snippetId || metadata?.exact_model || metadata?.signature_hash) && <dl className="copilot-whitelist-meta" aria-label={t("Thông tin quy trình")}>
      {whitelist.snippetId && <div><dt>{t("Mã quy trình")}</dt><dd><code>{whitelist.snippetId}</code></dd></div>}
      {metadata?.exact_model && <div><dt>{t("Model áp dụng")}</dt><dd><code>{metadata.exact_model}</code></dd></div>}
      {metadata?.signature_hash && <WhitelistSignature key={metadata.signature_hash} hash={metadata.signature_hash} />}
    </dl>}
    {!whitelist.verified && <p className="copilot-verification-note">
      <Info size={18} aria-hidden="true" /> {t("Thiếu xác nhận nguồn quy trình từ Backend. Phê duyệt bị khóa.")}
    </p>}
    <section className="copilot-detail-section" aria-labelledby="copilot-prerequisites-title">
      <h4 id="copilot-prerequisites-title">{t("Điều kiện tiên quyết")}</h4>
      {prerequisites.length > 0
        ? <>
          <p className="copilot-whitelist-source">{t("Theo dữ liệu Backend cung cấp.")}</p>
          <ul className="copilot-whitelist-checklist" role="list">{prerequisites.map((fact, index) => <li key={index}>
            <PrerequisiteIcon size={17} aria-hidden="true" /><span>{fact}</span>
          </li>)}</ul>
        </>
        : <p className="copilot-detail-muted">{t("Backend chưa cung cấp danh sách điều kiện tiên quyết đã xác minh.")}</p>}
    </section>
    {editScope.length > 0 && <section className="copilot-detail-section" aria-labelledby="copilot-edit-scope-title">
      <h4 id="copilot-edit-scope-title">{t("Phạm vi chỉnh sửa")}</h4>
      <dl className="copilot-whitelist-scope">
        {editScope.map(({ label, allowed }) => <div key={label}>
          <dt>{allowed ? <Pencil size={16} aria-hidden="true" /> : <Lock size={16} aria-hidden="true" />}<span>{t(label)}</span></dt>
          <dd>{allowed ? t('Cho phép chỉnh sửa') : t('Khóa chỉnh sửa')}</dd>
        </div>)}
      </dl>
    </section>}
    {procedure.trim() && <section className="copilot-detail-section" aria-labelledby="copilot-procedure-title">
      <h4 id="copilot-procedure-title">{t("Các bước quy trình")}</h4>
      <ProcedureContent text={procedure} />
    </section>}
    {warning && <section className="copilot-safety-panel" aria-labelledby="copilot-safety-title">
      <h4 id="copilot-safety-title"><ShieldAlert size={19} aria-hidden="true" /> {t("Cảnh báo bắt buộc")}</h4>
      <pre className="copilot-verbatim">{warning}</pre>
    </section>}
  </section>
}

export default function ReviewApprovalPanel({ ticket, onApproved, onSuggestionBlocked, refreshVersion = 0, escalationPending = false, handoff }: {
  ticket: Ticket
  onApproved: () => Promise<void>
  onSuggestionBlocked: (blocked: boolean) => void
  refreshVersion?: number
  escalationPending?: boolean
  handoff?: CopilotDraft['emergencyRoute']
}) {
  const t = useTranslate()
  const { role, token, signIn } = useAuth()
  const english = useSettings().language === 'en'
  const canReview = role === 'ENGINEER'
  const demo = isCopilotDemo(token)
  const canExport = demo ? canReview : role === 'STAFF' || role === 'ENGINEER' || role === 'ADMIN'
  const [data, setData] = useState<CopilotDraft | null>(null)
  const ticketEscalated = ticket.safetyLabel || data?.is_hazard_escalated || Boolean(data?.emergencyRoute) ||
    ['HAZARD_ESCALATED', 'ESCALATED'].includes(ticket.status)
  const ticketFinal = !demo && ['RESOLVED', 'CLOSED', 'AI_SOLVED'].includes(ticket.status)
  const copilotUnavailable = ticketEscalated || escalationPending
  const [now, setNow] = useState(Date.now)
  const [exportDenial, setExportDenial] = useState<{ message: string; reapproval: boolean } | null>(null)
  const [target, setTarget] = useState<OutcomeStatus | ''>('')
  const [actor, setActor] = useState('')
  const [evidenceDate, setEvidenceDate] = useState('')
  const [source, setSource] = useState('')
  const [outcomeNote, setOutcomeNote] = useState('')
  const [draft, setDraft] = useState('')
  const [loading, setLoading] = useState(true)
  const [generating, setGenerating] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const [reason, setReason] = useState('')
  const [reasonCategory, setReasonCategory] = useState('')
  const [reviewError, setReviewError] = useState('')
  const [selected, setSelected] = useState<Citation | null>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const rejectButton = useRef<HTMLButtonElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const version = useRef(0)
  const route = data?.emergencyRoute ?? (!loading && !error && !exportDenial ? handoff : undefined)
  const isHold = data?.status === 'HOLD'
  const whitelist = data ? getWhitelistDraft(data) : undefined
  const placeholders = findDraftPlaceholders(draft, Boolean(whitelist))
  const canApproveDraft = (!whitelist || whitelist.verified) && !placeholders.length && !copilotUnavailable
  const blocked = data ? approvalBlockReason(data, now) : ''
  // A refresh alone must not erase a server rejection of the same approval.
  const activeDenial = exportDenial
  const exportDenied = activeDenial?.message ?? ''
  const safetyLocked = Boolean(data?.sourceWarning) || Boolean(activeDenial && !activeDenial.reapproval) || /AI_EMERGENCY_DISABLED/i.test(data?.invalidation_reason ?? '')
  const suggestionBlocked = loading || isHold || copilotUnavailable || Boolean(exportDenied || blocked || error) || placeholders.length > 0
  useEffect(() => { onSuggestionBlocked(suggestionBlocked) }, [suggestionBlocked, onSuggestionBlocked])
  function handleError(cause: unknown, fallback: string) {
    const denial = copilotSafetyDenial(cause)
    if (denial) { setExportDenial(denial); setError(''); return denial }
    setError(cause instanceof Error ? cause.message : fallback)
    return null
  }
  const requiresEvidence = target === 'action_verified' || target === 'action_reported' || target === 'customer_confirmed_resolved'
  const canRecord = !demo && (role === 'STAFF' || role === 'ENGINEER')
  const reapproval = !copilotUnavailable && data?.approval_status === 'APPROVED' && Boolean(blocked || activeDenial?.reapproval || findDraftPlaceholders(data.draft, Boolean(whitelist)).length)
  const reviewable = data?.approval_status === 'PENDING' && !ticketFinal && !copilotUnavailable
  const allowedTargets: OutcomeStatus[] = data?.outcome_status === 'administratively_closed' || data?.outcome_status === 'customer_confirmed_resolved' ? ['reopened']
    : data?.outcome_status === 'exported' ? ['action_reported', 'awaiting_customer', 'administratively_closed']
    : data?.outcome_status === 'action_reported' ? ['action_verified', 'awaiting_customer', 'customer_confirmed_resolved', 'administratively_closed']
    : data?.outcome_status === 'action_verified' ? ['awaiting_customer', 'customer_confirmed_resolved', 'administratively_closed']
    : data?.outcome_status === 'awaiting_customer' ? ['customer_confirmed_resolved', 'administratively_closed']
    : data?.outcome_status === 'reopened' ? ['action_reported', 'action_verified', 'awaiting_customer', 'customer_confirmed_resolved', 'administratively_closed']
    : data?.outcome_status === 'approved' ? ['action_reported', 'administratively_closed'] : []
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])
  useEffect(() => { setExportDenial(null) }, [ticket.id, ticket.backendId, token])
  useEffect(() => {
    const request = ++version.current
    setLoading(true); setGenerating(false); setBusy(false); setData(null); setDraft(''); setError(''); setSelected(null); setReason(''); setReasonCategory(''); setReviewError(''); setTarget(''); setActor(''); setEvidenceDate(''); setSource(''); setOutcomeNote('')
    dialog.current?.close()
    getCopilot(ticket, token).then(value => {
      if (request === version.current) { setData(value); setDraft(value?.draft ?? '') }
    }).catch((cause: unknown) => {
      if (request === version.current) handleError(cause, 'Không thể tải bản nháp.')
    }).finally(() => { if (request === version.current) setLoading(false) })
    return () => { version.current++ }
  }, [ticket.id, ticket.backendId, ticket.productId, ticket.description, ticket.title, token, retry, refreshVersion]) // Reload when ticket/session changes or a ticket mutation can invalidate approval.

  async function generate() {
    if (loading || data || error || exportDenied || ticketFinal || copilotUnavailable || !ticket.backendId || !token) return
    const request = version.current
    setLoading(true); setGenerating(true); setError('')
    try {
      const value = await getCopilot(ticket, token, true)
      if (request === version.current) { setData(value); setDraft(value?.draft ?? '') }
    } catch (cause) {
      if (request === version.current) handleError(cause, 'Không thể tạo bản nháp.')
    } finally {
      if (request === version.current) { setLoading(false); setGenerating(false) }
    }
  }

  async function review(action: 'approve' | 'reject') {
    if (!data || busy || !canReview || isHold || !(reviewable || (action === 'approve' && reapproval)) || !draft.trim() ||
      (action === 'approve' && (!canApproveDraft || safetyLocked)) || (action === 'reject' && (!reasonCategory || !reason.trim()))) return
    const request = version.current
    setBusy(true); setError(''); setReviewError('')
    try {
      const rejectionReason = action === 'reject' ? `[${reasonCategory}] ${reason.trim()}` : ''
      const updated = await reviewCopilot(ticket, token, data, action, draft, rejectionReason, Boolean(activeDenial?.reapproval || findDraftPlaceholders(data.draft, Boolean(whitelist)).length))
      if (request !== version.current) return
      setData(updated); setDraft(updated.draft)
      if (action === 'approve') { setExportDenial(null); if (!demo) await onApproved() }
      dialog.current?.close(); rejectButton.current?.focus()
    } catch (cause) {
      if (request === version.current) {
        const denial = handleError(cause, 'Không thể cập nhật phê duyệt.')
        if (action === 'reject') setReviewError(denial?.message ?? (cause instanceof Error ? cause.message : 'Không thể cập nhật phê duyệt.'))
      }
    } finally { if (request === version.current) setBusy(false) }
  }
  async function exportPdf() {
    if (!data || isHold || copilotUnavailable || data.approval_status !== 'APPROVED' || busy || !canExport || blocked || exportDenied || placeholders.length || draft !== data.draft) return
    const request = version.current
    setBusy(true); setError('')
    try {
      if (demo) printDemoCopilotPdf(ticket, token, data)
      else {
        // Recheck authoritative approval immediately before requesting the PDF.
        const fresh = await getCopilot(ticket, token)
        if (request !== version.current) return
        if (!fresh) throw new Error('Không tìm thấy bản duyệt từ Backend.')
        setData(fresh); setDraft(fresh.draft)
        await exportCopilotPdf(ticket, token, fresh)
        const saved = await getCopilot(ticket, token)
        if (request === version.current && saved) { setData(saved); setDraft(saved.draft) }
      }
    } catch (cause) {
      if (request === version.current) {
        if (handleError(cause, 'Không thể xuất PDF.')) {
          try {
            const fresh = await getCopilot(ticket, token)
            if (request === version.current && fresh) { setData(fresh); setDraft(fresh.draft) }
          } catch { /* Preserve the denial and keep export locked. */ }
        }
      }
    } finally { if (request === version.current) setBusy(false) }
  }
  async function recordOutcome() {
    if (!data || busy || !canRecord || !target || !allowedTargets.includes(target)) return
    if (requiresEvidence && (!actor.trim() || !evidenceDate || !source.trim())) return
    const request = version.current
    setBusy(true); setError('')
    try {
      await updateCopilotOutcome(ticket, token, { outcome_status: target, actor: actor.trim() || undefined,
        timestamp: evidenceDate ? new Date(evidenceDate).toISOString() : undefined,
        evidence_source: source.trim() || undefined, note: outcomeNote.trim() || undefined })
      if (request === version.current) { setTarget(''); setActor(''); setEvidenceDate(''); setSource(''); setOutcomeNote('') }
      const saved = await getCopilot(ticket, token)
      if (!saved) throw new Error('Đã gửi cập nhật nhưng chưa đồng bộ được kết quả từ Backend. Vui lòng đồng bộ lại.')
      const outcome = await getCopilotOutcome(ticket, token)
      if (request === version.current) {
        setData({ ...saved, ...outcome }); setDraft(saved.draft); setTarget(''); setActor(''); setEvidenceDate(''); setSource(''); setOutcomeNote('')
      }
    } catch (cause) {
      if (request === version.current) handleError(cause, 'Không thể ghi nhận kết quả.')
    } finally { if (request === version.current) setBusy(false) }
  }
  const dirty = data !== null && draft !== data.draft
  const draftHint = placeholders.length
    ? (english ? 'Fill in the placeholders listed above.' : 'Điền các placeholder được liệt kê ở trên.')
    : ''
  const reviewHint = busy ? t('Đang xử lý…')
    : !draft.trim() ? (english ? 'The draft is empty.' : 'Bản nháp đang trống.')
    : safetyLocked ? (english ? 'Approval is locked. Check the Copilot safety notice.' : 'Phê duyệt bị khóa. Kiểm tra cảnh báo an toàn của Copilot.')
    : whitelist && !whitelist.verified ? (english ? 'Approval requires a verified procedure.' : 'Cần xác minh quy trình trước khi duyệt.')
    : draftHint
  const pdfHint = busy ? t('Đang xử lý…')
    : ticketEscalated ? (english ? 'Emergency escalation prevents PDF export.' : 'Ticket đã chuyển cấp khẩn nên không thể xuất PDF.')
    : escalationPending ? (english ? 'Waiting for escalation verification.' : 'Đang chờ xác minh chuyển cấp.')
    : exportDenied || blocked ? t(exportDenied || blocked)
    : draftHint || (dirty ? (english ? 'Approve the edited draft before exporting.' : 'Cần duyệt lại bản nháp đã sửa trước khi xuất PDF.') : '')
  return <section className="panel crm30-review" aria-labelledby="copilot-title" aria-busy={(loading && !generating) || busy}>
    <div className="crm30-header">
      <div className="copilot-identity">
        <span className="enterprise-icon"><Sparkles size={19} aria-hidden="true" /></span>
        <div><span>SongNhat Copilot</span><h2 ref={heading} tabIndex={-1} id="copilot-title">{isHold || whitelist ? t('Gói hỗ trợ Copilot') : t('Bản nháp Copilot AI')}</h2></div>
      </div>
      {!isHold && data?.approval_status && <span role="status" className={`crm30-status crm30-status-${data.approval_status.toLowerCase()}`}>{data.approval_status === 'PENDING' ? (ticketFinal ? t('Ticket đã xử lý') : t('Chờ duyệt')) : data.approval_status === 'APPROVED' ? t('Đã duyệt') : t('Đã từ chối')}</span>}
    </div>
    {isCopilotDemo(token) && <label className="crm30-label">{t("Vai trò demo")}
      <select aria-label={t("Vai trò demo")} value={role ?? 'ADMIN'} disabled={busy || loading} onChange={event => {
        setError('')
        void signIn(createDemoToken(DEMO_EMAIL, DEMO_PASSWORD, event.target.value as UserRole)).catch(() => setError('Không thể đổi vai trò demo.'))
      }}>
        <option value="ADMIN">{t("ADMIN — chỉ xem")}</option>
        <option value="STAFF">{t("STAFF — chỉ xem")}</option>
        <option value="ENGINEER">{t("ENGINEER — chỉnh sửa và duyệt")}</option>
        <option value="MANAGER">{english ? 'MANAGER — view only' : 'MANAGER — chỉ xem'}</option>
      </select>
    </label>}
    {loading && <div className={`detail-skeleton${generating ? ' copilot-generating' : ''}`}>
      {generating
        ? <p className="enterprise-inline subtitle" role="status"><LoaderCircle className="motion-busy-icon" size={16} aria-hidden="true" /> {t("Đang tạo bản nháp…")}</p>
        : <p className="sr-only" role="status">{t("Đang tải bản nháp…")}</p>}
      <span className="motion-skeleton skeleton-short" aria-hidden="true" />
      <span className="motion-skeleton skeleton-content" aria-hidden="true" />
    </div>}
    {ticketEscalated && <SafetyBanner message={english ? 'Emergency escalation is active. Copilot generation, approval and export are blocked.' : 'Ticket đã chuyển cấp khẩn. Không tạo, phê duyệt hoặc xuất nội dung Copilot.'} />}
    {ticketEscalated && !loading && !error && !exportDenied && !route && <p className="crm30-helper" role="status">
      {english ? 'The API returned no handoff details. The receiving contact and task are unconfirmed.'
        : 'API chưa trả thông tin bàn giao. Chưa xác minh được đầu mối tiếp nhận và tác vụ.'}
    </p>}
    {route && <section className="copilot-detail-card">
      <h3>{english ? 'Saved escalation details' : 'Thông tin chuyển cấp đã lưu'}</h3>
      <dl className="copilot-detail-meta">
        {route.queue && <div><dt>{english ? 'Queue' : 'Hàng đợi'}</dt><dd>{route.queue}</dd></div>}
        {route.processId && <div><dt>{english ? 'Process instance ID' : 'Mã phiên quy trình'}</dt><dd>{route.processId}</dd></div>}
        {route.task && <div><dt>{english ? 'Task' : 'Tác vụ'}</dt><dd>{route.task}</dd></div>}
        {route.routedAt && <div><dt>{english ? 'Escalated at' : 'Thời điểm chuyển cấp'}</dt><dd>{formatTime(route.routedAt, english)}</dd></div>}
        <div><dt>{english ? 'Receiving team' : 'Đầu mối tiếp nhận'}</dt>
          <dd>{english && route.target === 'Kỹ sư an toàn trực ca' ? 'On-duty safety engineer' : route.target || t('Chưa cung cấp')}</dd></div>
        <div><dt>{english ? 'Receiving contact' : 'Liên hệ tiếp nhận'}</dt><dd>{route.contact || t('Chưa cung cấp')}</dd></div>
        {route.processId?.startsWith('local-hazard-') && <div><dt>{english ? 'Verification' : 'Xác minh'}</dt>
          <dd>{english ? 'Local ID. Camunda handoff is unconfirmed.' : 'Mã cục bộ. Chưa xác minh bàn giao trên Camunda.'}</dd></div>}
      </dl>
    </section>}
    {escalationPending && !ticketEscalated && <p className="enterprise-notice is-error"><ShieldAlert size={18} aria-hidden="true" /> {t("Đang xác minh chuyển cấp khẩn. Tạm khóa thao tác Copilot.")}</p>}
    {(exportDenied || blocked) && <SafetyBanner message={exportDenied || blocked} />}
    {isHold && data?.hold_reason_code === 'AI_EMERGENCY_DISABLED' && <SafetyBanner message={t("Công tắc tắt khẩn AI đang bật. Hãy tra cứu tài liệu thủ công.")} />}
    {data && safetyLocked && <button type="button" className="secondary-button" disabled={busy || loading} onClick={() => {
      // An explicit retry rechecks current Backend state; a failed check restores the lock.
      setExportDenial(null); setRetry(value => value + 1)
    }}>{t("Kiểm tra lại trạng thái Copilot")}</button>}
    {error && <WorkspaceState status="error" title={data ? t('Không thể hoàn tất thao tác') : t('Không tải được bản nháp')} description={t(error)} compact />}
    {!loading && !data && <>
      {(error || exportDenied) && <button className="secondary-button" onClick={() => { if (safetyLocked) setExportDenial(null); setRetry(value => value + 1) }}>{t("Tải lại bản nháp")}</button>}
      {!ticketEscalated && !error && !exportDenied && <p className="crm30-helper">{t("Ticket chưa có bản nháp Copilot.")}</p>}
      {!error && !exportDenied && !ticketFinal && !copilotUnavailable && ticket.backendId && <button className="primary-button" onClick={() => void generate()}><Sparkles size={16} aria-hidden="true" /> {t("Tạo bản nháp")}</button>}
    </>}
    {data && <>
      {isHold && <HoldDetails data={data} />}
      <ReviewFacts data={data} />
      {!demo && (!isHold || data.outcome_status) && <section className="copilot-facts" aria-labelledby="crm86-outcome-title">
        <h3 id="crm86-outcome-title">{t("Vòng đời đầu ra")}</h3>
        <p aria-live="polite"><strong className="enterprise-tag">{data.outcome_status ? t(outcomeLabels[data.outcome_status]) : t('Chưa có dữ liệu trạng thái đầu ra')}</strong></p>
        <p className="crm30-helper">{t("Độc lập với trạng thái ticket. Xuất PDF không đồng nghĩa đã gửi/đã xử lý.")}</p>
        {!isHold && data.approval_status === 'APPROVED' && <p>{t("Hạn phê duyệt (1 ngày làm việc):")} {data.approval_expires_at && Number.isFinite(Date.parse(data.approval_expires_at)) ? <time dateTime={data.approval_expires_at}>{formatTime(data.approval_expires_at, english)}</time> : t('Backend chưa cung cấp')}</p>}
        {data.outcome_evidence?.actor && <p>{t("Người ghi nhận gần nhất:")} {data.outcome_evidence.actor}</p>}
        {data.outcome_evidence?.timestamp && <p>{t("Thời điểm:")} {formatTime(data.outcome_evidence.timestamp, english)}</p>}
        {data.outcome_evidence?.evidence_source && <p>{t("Nguồn chứng cứ:")} {data.outcome_evidence.evidence_source}</p>}
        {Boolean(data.outcome_evidence?.history?.length) && <details><summary>{t("Lịch sử ghi nhận")}</summary><ul>{data.outcome_evidence?.history?.map((entry, i) => <li key={i}>{entry.outcome_status ? t(outcomeLabels[entry.outcome_status]) : t('Ghi nhận')} — {entry.actor} {entry.timestamp && formatTime(entry.timestamp, english)} {entry.evidence_source && `— ${entry.evidence_source}`} {entry.note && `— ${entry.note}`}</li>)}</ul></details>}
        {!isHold && canRecord && allowedTargets.length > 0 && <form style={{ display: 'grid', gap: 10, margin: '12px 0' }} onSubmit={event => { event.preventDefault(); void recordOutcome() }}>
          <label className="crm30-label">{t("Cập nhật kết quả")}<select className="crm30-editor" style={{ minHeight: 40, height: 40, padding: '8px 10px', boxSizing: 'border-box', marginTop: 4, resize: 'none' }} value={target} disabled={busy} onChange={event => { setTarget(event.target.value as OutcomeStatus | ''); setActor(''); setEvidenceDate(''); setSource(''); setOutcomeNote('') }}><option value="">{t("Chọn trạng thái")}</option>{allowedTargets.map(value => <option key={value} value={value}>{t(outcomeLabels[value])}</option>)}</select></label>
          {target && <>
            {requiresEvidence && <>
              <label className="crm30-label">{target === 'action_verified' ? (english ? 'Performed by' : 'Người thực hiện') : t("Người ghi nhận")}<input className="crm30-editor" style={{ minHeight: 40, height: 40, padding: '8px 10px', boxSizing: 'border-box', marginTop: 4, resize: 'none' }} required value={actor} disabled={busy} onChange={event => setActor(event.target.value)} /></label>
              <label className="crm30-label">{t("Ngày và giờ chứng cứ")}<input className="crm30-editor" style={{ minHeight: 40, height: 40, padding: '8px 10px', boxSizing: 'border-box', marginTop: 4, resize: 'none' }} type="datetime-local" required value={evidenceDate} disabled={busy} onChange={event => setEvidenceDate(event.target.value)} /></label>
              <label className="crm30-label">{t("Nguồn chứng cứ")}<textarea className="crm30-editor" style={{ minHeight: 72, padding: '8px 10px', boxSizing: 'border-box', marginTop: 4 }} required rows={2} value={source} disabled={busy} onChange={event => setSource(event.target.value)} placeholder={t("Email, biên bản hoặc mã chứng cứ")} /></label>
            </>}
            <label className="crm30-label">{t("Ghi chú (không bắt buộc)")}<textarea className="crm30-editor" style={{ minHeight: 72, padding: '8px 10px', boxSizing: 'border-box', marginTop: 4 }} rows={2} value={outcomeNote} disabled={busy} onChange={event => setOutcomeNote(event.target.value)} /></label>
            {requiresEvidence && (!actor.trim() || !evidenceDate || !source.trim()) && <p className="crm30-helper">
              {english ? 'Enter the recorder, evidence date and time, and source to save.' : 'Nhập người ghi nhận, ngày giờ và nguồn chứng cứ để lưu.'}
            </p>}
            <button className="secondary-button" disabled={busy || (requiresEvidence && (!actor.trim() || !evidenceDate || !source.trim()))}>{t("Lưu kết quả")}</button>
          </>}
        </form>}
        {!isHold && <button type="button" className="secondary-button" disabled={busy} onClick={() => setRetry(value => value + 1)}>{t("Đồng bộ vòng đời")}</button>}
      </section>}
      <TechnicalMetadata data={data} />
      <div className="copilot-intent"><span>{t("Loại yêu cầu")}</span><strong>{t(intentLabels[data.intent] ?? data.intent)}</strong></div>
      {data.is_hazard_escalated && <p role="alert" className="enterprise-notice is-error"><ShieldAlert size={18} aria-hidden="true" /> {t("Cảnh báo an toàn: cần chuyển xử lý chuyên trách.")}</p>}
      {!isHold && data.missing_facts && data.missing_facts.length > 0 && <div className="copilot-facts"><strong className="enterprise-icon-title"><ClipboardList size={16} aria-hidden="true" /> {t("Thông tin AI cần bổ sung")}</strong><ul>{data.missing_facts.map((fact, index) => <li key={index}>{fact}</li>)}</ul></div>}
      {isCopilotDemo(token) && <p className="crm30-helper">{t("Dữ liệu demo. Phê duyệt được giữ trong phiên chạy; xuất PDF mở hộp thoại in, chọn Lưu dưới dạng PDF.")}</p>}
      {!isHold && (whitelist ? <WhitelistDetails whitelist={whitelist} /> : <>
        <label className="crm30-label copilot-draft-heading" htmlFor="copilot-draft"><Pencil size={16} aria-hidden="true" /> {t("Nội dung phản hồi khách hàng")}</label>
        <textarea id="copilot-draft" className="crm30-editor motion-content-ready" rows={8} value={draft} aria-invalid={placeholders.length > 0} aria-describedby={placeholders.length ? "copilot-placeholder-warning" : undefined} readOnly={!canReview || busy || !(reviewable || reapproval)} onChange={event => setDraft(event.target.value)} />
        {dirty && <p className="crm30-helper">{t("Có chỉnh sửa chưa lưu. Nội dung sẽ được gửi kèm khi phê duyệt hoặc từ chối.")}</p>}
      </>)}
      {!isHold && placeholders.length > 0 && <div id="copilot-placeholder-warning" role="alert" className="enterprise-notice is-error">
        <ShieldAlert size={20} aria-hidden="true" />
        <div style={{ minWidth: 0, overflowWrap: 'anywhere' }}>
          <strong>{t("Bản nháp còn placeholder chưa điền. Phê duyệt và xuất PDF bị khóa.")}</strong>
          <ul>{placeholders.map(value => <li key={value}><code>{value}</code></li>)}</ul>
        </div>
      </div>}
      <section className="copilot-citations" aria-labelledby="copilot-evidence-title">
        <div className="enterprise-section-heading">
          <h3 id="copilot-evidence-title" className="enterprise-icon-title"><BookOpen size={17} aria-hidden="true" /> {t("Bằng chứng và trích dẫn")}</h3>
          <span className="enterprise-tag">{data.citations.length} {t("nguồn")}</span>
        </div>
        {data.citations.length === 0 && <p className="crm30-helper">{t("Chưa có trích dẫn.")}</p>}
        {data.citations.map((item, index) => {
          const outdated = isOutdatedSource(item)
          return (
            <button
              key={`${item.id}-${index}`}
              type="button"
              className="evidence-source-button"
              aria-haspopup="dialog"
              aria-label={t(`Xem tài liệu nguồn · ${item.document} · Trang ${item.page}${outdated ? ' ' + t('· Tài liệu đã hết hiệu lực') : ''}`)}
              onClick={() => setSelected(item)}
            >
              <FileText size={18} aria-hidden="true" />
              <span>
                <strong>{item.document}</strong>
                <small>{item.id} {t("· Trang")} {item.page}{item.section ? ` · ${item.section}` : ''}</small>
                {outdated && <span className="kb-source-warning"><ShieldAlert size={16} aria-hidden="true" /> {t("Tài liệu đã hết hiệu lực")}</span>}
              </span>
              <ArrowUpRight size={16} aria-hidden="true" />
            </button>
          )
        })}
      </section>
      {!isHold && data.approval_status === 'REJECTED' && <p className="crm30-reason"><strong>{t("Lý do từ chối:")}</strong> {data.rejection_reason || t('Chưa có lý do.')}</p>}
      {!isHold && canReview && (reviewable || reapproval) && <section className="copilot-action-group" aria-labelledby="review-actions-title">
        <h3 id="review-actions-title"><ShieldCheck size={17} aria-hidden="true" /> {english ? 'Draft review' : 'Thẩm định bản nháp'}</h3>
        {reviewHint && <p className="crm30-helper" id="review-hint">{reviewHint}</p>}
        <div className="crm30-actions">
        {reviewable && <button ref={rejectButton} className="crm30-neutral" aria-describedby={busy || !draft.trim() ? 'review-hint' : undefined} disabled={busy || !draft.trim()} onClick={() => { setReason(''); setReasonCategory(''); setReviewError(''); setError(''); dialog.current?.removeAttribute('aria-hidden'); dialog.current?.showModal() }}>{t("Từ chối")}</button>}
        <button className="crm30-approve" aria-describedby={reviewHint ? 'review-hint' : undefined} disabled={busy || !draft.trim() || !canApproveDraft || safetyLocked} onClick={() => void review('approve')}>
          {busy ? <LoaderCircle className="motion-busy-icon" size={16} aria-hidden="true" /> : <Check size={16} aria-hidden="true" />}
          {busy ? t('Đang xử lý…') : reapproval ? t('Duyệt lại') : t('Phê duyệt')}
        </button>
        </div>
      </section>}
      {!isHold && data.approval_status === 'APPROVED' && canExport && <section className="copilot-action-group" aria-labelledby="pdf-actions-title">
        <h3 id="pdf-actions-title"><FileText size={17} aria-hidden="true" /> {english ? 'Approved document' : 'Tài liệu đã duyệt'}</h3>
        {pdfHint && <p className="crm30-helper" id="pdf-hint">{pdfHint}</p>}
        <button className="primary-button" aria-describedby={pdfHint ? 'pdf-hint' : undefined} disabled={busy || copilotUnavailable || dirty || placeholders.length > 0 || Boolean(blocked || exportDenied)} onClick={() => void exportPdf()}><Download size={16} aria-hidden="true" /> {t("Xuất PDF")}</button>
      </section>}
      {!isHold && data.approval_status === 'APPROVED' && !canExport && <p className="crm30-helper">
        {english ? 'Your role cannot export PDFs.' : 'Vai trò hiện tại không có quyền xuất PDF.'}
      </p>}
      {!isHold && ticketFinal && data.approval_status === 'PENDING' && <p className="crm30-helper">
        {english ? 'This ticket is complete. Draft review is unavailable.' : 'Ticket đã xử lý nên không thể thẩm định bản nháp.'}
      </p>}
      {!isHold && !canReview && <p className="enterprise-notice"><Info size={17} aria-hidden="true" /> {english ? 'Only engineers can approve technical drafts.' : 'Chỉ kỹ sư có quyền phê duyệt bản nháp kỹ thuật.'}</p>}
    </>}
    <dialog ref={dialog} className="copilot-reject-dialog" aria-labelledby="reject-title" onCancel={event => { if (busy) event.preventDefault() }} onClose={() => {
      if (dialog.current?.open) return
      rejectButton.current?.focus()
      if (document.activeElement !== rejectButton.current) heading.current?.focus({ preventScroll: true })
      dialog.current?.setAttribute('aria-hidden', 'true')
    }}>
      <form onSubmit={event => { event.preventDefault(); void review('reject') }}>
        <h2 id="reject-title">{t("Từ chối / Yêu cầu chỉnh sửa")}</h2>
        <label htmlFor="copilot-reason-category">{t("Danh mục lý do")}</label>
        <select id="copilot-reason-category" className="crm30-editor" style={{ minHeight: 40, height: 40, padding: "8px 10px", resize: "none" }} required autoFocus value={reasonCategory} disabled={busy} onChange={event => setReasonCategory(event.target.value)}>
          <option value="">{t("Chọn danh mục lý do")}</option>
          {rejectionCategories.map(category => <option key={category} value={category}>{t(category)}</option>)}
        </select>
        <label htmlFor="copilot-reason">{t("Ghi chú chi tiết")}</label>
        <textarea id="copilot-reason" style={{ minHeight: 100 }} required maxLength={1900} value={reason} disabled={busy} onChange={event => setReason(event.target.value)} />
        {(!reasonCategory || !reason.trim()) && <p className="crm30-helper">{english ? 'Select a category and enter a reason to confirm.' : 'Chọn nhóm lý do và nhập lý do để xác nhận.'}</p>}
        {reviewError && <p role="alert">{t(reviewError)}</p>}
        <div className="crm30-actions"><button type="button" className="crm30-neutral" disabled={busy} onClick={() => dialog.current?.close()}>{t("Hủy")}</button>
          <button className="crm30-reject-confirm" disabled={busy || !reasonCategory || !reason.trim()}>
            {busy && <LoaderCircle className="motion-busy-icon" size={16} aria-hidden="true" />}
            {busy ? t('Đang xử lý…') : t('Xác nhận từ chối')}
          </button></div>
      </form>
    </dialog>
    <SourceViewer excerpt={selected} onClose={() => setSelected(null)} illustrative={isCopilotDemo(token)} focusExcerpt />
  </section>
}
