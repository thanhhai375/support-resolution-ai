import { ArrowUpRight, BookOpen, Check, ClipboardList, Download, FileText, Info, LoaderCircle, ShieldAlert, Sparkles } from 'lucide-react'
import { createDemoToken, DEMO_EMAIL, DEMO_PASSWORD } from '../auth/demo'
import type { UserRole } from '../auth/token'
import { useEffect, useRef, useState } from 'react'
import type { Ticket } from '../types/ticket'
import { useAuth } from '../auth/AuthProvider'
import { approvalBlockReason, CopilotApiError, outcomeLabels, getCopilotOutcome, updateCopilotOutcome, exportCopilotPdf, getCopilot, isCopilotDemo, printDemoCopilotPdf, reviewCopilot, type CopilotDraft, type OutcomeStatus } from '../services/copilotService'
import SourceViewer from './SourceViewer'
import WorkspaceState from './WorkspaceState'
import { isOutdatedSource, type KnowledgeExcerpt } from '../data/knowledge'
import './ReviewApprovalPanel.css'

const intentLabels: Record<string, string> = {
  DOCUMENT_REQUEST: 'Yêu cầu tài liệu',
  SERVICE_PROGRESS: 'Tiến độ dịch vụ',
  TECHNICAL_ESCALATION: 'Chuyển tuyến kỹ thuật',
}

export default function ReviewApprovalPanel({ ticket, onApproved, refreshVersion = 0 }: { ticket: Ticket; onApproved: () => Promise<void>; refreshVersion?: number }) {
  const { role, token, signIn } = useAuth()
  const canReview = role === 'ENGINEER' || role === 'MANAGER'
  const demo = isCopilotDemo(token)
  const canExport = demo ? canReview : role === 'STAFF' || role === 'ENGINEER' || role === 'ADMIN'
  const ticketFinal = !isCopilotDemo(token) && ['RESOLVED', 'CLOSED', 'AI_SOLVED'].includes(ticket.status)
  const [data, setData] = useState<CopilotDraft | null>(null)
  const [now, setNow] = useState(Date.now)
  const [exportDenial, setExportDenial] = useState<{ message: string; expiry: string | null; reapproval: boolean } | null>(null)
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
  const [selected, setSelected] = useState<KnowledgeExcerpt | null>(null)
  const dialog = useRef<HTMLDialogElement>(null)
  const rejectButton = useRef<HTMLButtonElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const version = useRef(0)
  const blocked = data ? approvalBlockReason(data, now) : ''
  // Keep a denial tied to the approval that was rejected; a new approval from Backend clears it.
  const activeDenial = exportDenial && data && (data.approval_expires_at ?? null) === exportDenial.expiry ? exportDenial : null
  const exportDenied = activeDenial?.message ?? ''
  const requiresEvidence = target === 'action_reported' || target === 'customer_confirmed_resolved'
  const canRecord = !demo && (role === 'STAFF' || role === 'ENGINEER')
  const reapproval = data?.approval_status === 'APPROVED' && Boolean(blocked || activeDenial?.reapproval)
  const reviewable = data?.approval_status === 'PENDING' && !ticketFinal
  const allowedTargets: OutcomeStatus[] = data?.outcome_status === 'administratively_closed' || data?.outcome_status === 'customer_confirmed_resolved' ? ['reopened']
    : data?.outcome_status === 'exported' ? ['action_reported', 'administratively_closed']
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
    setLoading(true); setGenerating(false); setBusy(false); setData(null); setDraft(''); setError(''); setSelected(null); setReason(''); setTarget(''); setActor(''); setEvidenceDate(''); setSource(''); setOutcomeNote('')
    dialog.current?.close()
    getCopilot(ticket, token).then(value => {
      if (request === version.current) { setData(value); setDraft(value?.draft ?? '') }
    }).catch((cause: unknown) => {
      if (request === version.current) setError(cause instanceof Error ? cause.message : 'Không thể tải bản nháp.')
    }).finally(() => { if (request === version.current) setLoading(false) })
    return () => { version.current++ }
  }, [ticket.id, ticket.backendId, ticket.productId, ticket.description, ticket.title, token, retry, refreshVersion]) // Reload when ticket/session changes or a ticket mutation can invalidate approval.

  async function generate() {
    if (loading || data || error || ticketFinal || !ticket.backendId || !token) return
    const request = version.current
    setLoading(true); setGenerating(true); setError('')
    try {
      const value = await getCopilot(ticket, token, true)
      if (request === version.current) { setData(value); setDraft(value?.draft ?? '') }
    } catch (cause) {
      if (request === version.current) setError(cause instanceof Error ? cause.message : 'Không thể tạo bản nháp.')
    } finally {
      if (request === version.current) { setLoading(false); setGenerating(false) }
    }
  }

  async function review(action: 'approve' | 'reject') {
    if (!data || busy || !canReview || data.status === 'HOLD' || !(reviewable || (action === 'approve' && reapproval)) || !draft.trim() || (action === 'reject' && !reason.trim())) return
    const request = version.current
    setBusy(true); setError('')
    try {
      const updated = await reviewCopilot(ticket, token, data, action, draft, reason.trim(), Boolean(activeDenial?.reapproval))
      if (request !== version.current) return
      setData(updated); setDraft(updated.draft)
      if (action === 'approve') { setExportDenial(null); if (!demo) await onApproved() }
      dialog.current?.close(); rejectButton.current?.focus()
    } catch (cause) {
      if (request === version.current) setError(cause instanceof Error ? cause.message : 'Không thể cập nhật phê duyệt.')
    } finally { if (request === version.current) setBusy(false) }
  }
  async function exportPdf() {
    if (!data || data.approval_status !== 'APPROVED' || busy || !canExport || blocked || exportDenied) return
    const request = version.current
    setBusy(true); setError('')
    let attemptedExpiry = data.approval_expires_at ?? null
    try {
      if (demo) printDemoCopilotPdf(ticket, token, data)
      else {
        // Recheck authoritative approval immediately before requesting the PDF.
        const fresh = await getCopilot(ticket, token)
        if (request !== version.current) return
        if (!fresh) throw new Error('Không tìm thấy bản duyệt từ Backend.')
        setData(fresh); setDraft(fresh.draft)
        attemptedExpiry = fresh.approval_expires_at ?? null
        await exportCopilotPdf(ticket, token, fresh)
        const saved = await getCopilot(ticket, token)
        if (request === version.current && saved) { setData(saved); setDraft(saved.draft) }
      }
    } catch (cause) {
      if (request === version.current) {
        setError(cause instanceof Error ? cause.message : 'Không thể xuất PDF.')
        const invalidApproval = cause instanceof CopilotApiError && (cause.status === 409 || (cause.status === 403 && /thu hồi|vô hiệu|hết hạn|revok|withdraw|supersed|no longer approved|cannot be exported/i.test(cause.detail)))
        if (invalidApproval) {
          setExportDenial({ message: `Backend từ chối xuất PDF (HTTP ${cause.status}). ${cause.detail} Cần kiểm tra quyền hoặc yêu cầu duyệt lại.`, expiry: attemptedExpiry, reapproval: cause.status === 409 })
          setError('')
          try {
            const fresh = await getCopilot(ticket, token)
            if (request === version.current && fresh) { setData(fresh); setDraft(fresh.draft) }
          } catch { /* Preserve the server denial and keep export locked. */ }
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
      if (request === version.current) setError(cause instanceof Error ? cause.message : 'Không thể ghi nhận kết quả.')
    } finally { if (request === version.current) setBusy(false) }
  }
  const dirty = data !== null && draft !== data.draft
  return <section className="panel crm30-review" aria-labelledby="copilot-title" aria-busy={(loading && !generating) || busy}>
    <div className="crm30-header">
      <div className="copilot-identity">
        <span className="enterprise-icon"><Sparkles size={19} aria-hidden="true" /></span>
        <div><span>SongNhat Copilot</span><h2 ref={heading} tabIndex={-1} id="copilot-title">Bản nháp Copilot AI</h2></div>
      </div>
      {data && <span role="status" className={`crm30-status crm30-status-${data.approval_status.toLowerCase()}`}>{data.status === 'HOLD' ? 'Tạm giữ xử lý' : data.approval_status === 'PENDING' ? (ticketFinal ? 'Ticket đã xử lý' : 'Chờ duyệt') : data.approval_status === 'APPROVED' ? 'Đã duyệt' : 'Đã từ chối'}</span>}
    </div>
    {isCopilotDemo(token) && <label className="crm30-label">Vai trò demo
      <select aria-label="Vai trò demo" value={role ?? 'ADMIN'} disabled={busy || loading} onChange={event => {
        setError('')
        void signIn(createDemoToken(DEMO_EMAIL, DEMO_PASSWORD, event.target.value as UserRole)).catch(() => setError('Không thể đổi vai trò demo.'))
      }}>
        <option value="ADMIN">ADMIN — chỉ xem</option>
        <option value="STAFF">STAFF — chỉ xem</option>
        <option value="ENGINEER">ENGINEER — chỉnh sửa và duyệt</option>
        <option value="MANAGER">MANAGER — chỉnh sửa và duyệt</option>
      </select>
    </label>}
    {loading && <div className={`detail-skeleton${generating ? ' copilot-generating' : ''}`}>
      {generating
        ? <p className="enterprise-inline subtitle" role="status"><LoaderCircle className="motion-busy-icon" size={16} aria-hidden="true" /> Đang tạo bản nháp…</p>
        : <p className="sr-only" role="status">Đang tải bản nháp…</p>}
      <span className="motion-skeleton skeleton-short" aria-hidden="true" />
      <span className="motion-skeleton skeleton-content" aria-hidden="true" />
    </div>}
    {error && <WorkspaceState status="error" title={data ? 'Không thể hoàn tất thao tác' : 'Không tải được bản nháp'} description={error} compact />}
    {!loading && !data && <>
      {error && <button className="secondary-button" onClick={() => setRetry(value => value + 1)}>Tải lại bản nháp</button>}
      {!error && <p className="crm30-helper">Ticket chưa có bản nháp Copilot.</p>}
      {!error && !ticketFinal && ticket.backendId && <button className="primary-button" onClick={() => void generate()}><Sparkles size={16} aria-hidden="true" /> Tạo bản nháp</button>}
    </>}
    {data && <>
      {!demo && <section className="copilot-facts" aria-labelledby="crm86-outcome-title">
        <h3 id="crm86-outcome-title">Vòng đời đầu ra</h3>
        <p aria-live="polite"><strong className="enterprise-tag">{data.outcome_status ? outcomeLabels[data.outcome_status] : 'Chưa có dữ liệu trạng thái đầu ra'}</strong></p>
        <p className="crm30-helper">Độc lập với trạng thái ticket. Xuất PDF không đồng nghĩa đã gửi/đã xử lý.</p>
        {data.approval_status === 'APPROVED' && <p>Hạn phê duyệt (1 ngày làm việc): {data.approval_expires_at && Number.isFinite(Date.parse(data.approval_expires_at)) ? <time dateTime={data.approval_expires_at}>{new Date(data.approval_expires_at).toLocaleString('vi-VN')}</time> : 'Backend chưa cung cấp'}</p>}
        {(blocked || exportDenied) && <p role="alert" className="enterprise-notice is-error"><ShieldAlert size={18} aria-hidden="true" /> {blocked || exportDenied} Vui lòng liên hệ người có quyền phê duyệt để kiểm tra và duyệt lại.</p>}
        {data.outcome_evidence?.actor && <p>Người ghi nhận gần nhất: {data.outcome_evidence.actor}</p>}
        {data.outcome_evidence?.timestamp && <p>Thời điểm: {new Date(data.outcome_evidence.timestamp).toLocaleString('vi-VN')}</p>}
        {data.outcome_evidence?.evidence_source && <p>Nguồn chứng cứ: {data.outcome_evidence.evidence_source}</p>}
        {Boolean(data.outcome_evidence?.history?.length) && <details><summary>Lịch sử ghi nhận</summary><ul>{data.outcome_evidence?.history?.map((entry, i) => <li key={i}>{entry.outcome_status ? outcomeLabels[entry.outcome_status] : 'Ghi nhận'} — {entry.actor} {entry.timestamp && new Date(entry.timestamp).toLocaleString('vi-VN')} {entry.evidence_source && `— ${entry.evidence_source}`} {entry.note && `— ${entry.note}`}</li>)}</ul></details>}
        {canRecord && allowedTargets.length > 0 && <form style={{ display: 'grid', gap: 10, margin: '12px 0' }} onSubmit={event => { event.preventDefault(); void recordOutcome() }}>
          <label className="crm30-label">Cập nhật kết quả<select className="crm30-editor" style={{ minHeight: 40, height: 40, padding: '8px 10px', boxSizing: 'border-box', marginTop: 4, resize: 'none' }} value={target} disabled={busy} onChange={event => { setTarget(event.target.value as OutcomeStatus | ''); setActor(''); setEvidenceDate(''); setSource(''); setOutcomeNote('') }}><option value="">Chọn trạng thái</option>{allowedTargets.map(value => <option key={value} value={value}>{outcomeLabels[value]}</option>)}</select></label>
          {target && <>
            {requiresEvidence && <>
              <label className="crm30-label">Người ghi nhận<input className="crm30-editor" style={{ minHeight: 40, height: 40, padding: '8px 10px', boxSizing: 'border-box', marginTop: 4, resize: 'none' }} required value={actor} disabled={busy} onChange={event => setActor(event.target.value)} /></label>
              <label className="crm30-label">Ngày và giờ chứng cứ<input className="crm30-editor" style={{ minHeight: 40, height: 40, padding: '8px 10px', boxSizing: 'border-box', marginTop: 4, resize: 'none' }} type="datetime-local" required value={evidenceDate} disabled={busy} onChange={event => setEvidenceDate(event.target.value)} /></label>
              <label className="crm30-label">Nguồn chứng cứ<textarea className="crm30-editor" style={{ minHeight: 72, padding: '8px 10px', boxSizing: 'border-box', marginTop: 4 }} required rows={2} value={source} disabled={busy} onChange={event => setSource(event.target.value)} placeholder="Email, biên bản hoặc mã chứng cứ" /></label>
            </>}
            <label className="crm30-label">Ghi chú (không bắt buộc)<textarea className="crm30-editor" style={{ minHeight: 72, padding: '8px 10px', boxSizing: 'border-box', marginTop: 4 }} rows={2} value={outcomeNote} disabled={busy} onChange={event => setOutcomeNote(event.target.value)} /></label>
            <button className="secondary-button" disabled={busy || (requiresEvidence && (!actor.trim() || !evidenceDate || !source.trim()))}>Lưu kết quả</button>
          </>}
        </form>}
        <button type="button" className="secondary-button" disabled={busy} onClick={() => setRetry(value => value + 1)}>Đồng bộ vòng đời</button>
      </section>}
      <div className="copilot-intent"><span>Loại yêu cầu</span><strong>{intentLabels[data.intent] ?? data.intent}</strong></div>
      {data.is_hazard_escalated && <p role="alert" className="enterprise-notice is-error"><ShieldAlert size={18} aria-hidden="true" /> Cảnh báo an toàn: cần chuyển xử lý chuyên trách.</p>}
      {data.missing_facts && data.missing_facts.length > 0 && <div className="copilot-facts"><strong className="enterprise-icon-title"><ClipboardList size={16} aria-hidden="true" /> Thông tin AI cần bổ sung</strong><ul>{data.missing_facts.map((fact, index) => <li key={index}>{fact}</li>)}</ul></div>}
      {data.status === 'HOLD' && <p role="alert" className="enterprise-notice is-error"><ShieldAlert size={18} aria-hidden="true" /> {data.hold_reason || 'Cần kỹ thuật viên kiểm tra trước khi tiếp tục.'}</p>}
      {isCopilotDemo(token) && <p className="crm30-helper">Dữ liệu demo. Phê duyệt được giữ trong phiên chạy; xuất PDF mở hộp thoại in, chọn Lưu dưới dạng PDF.</p>}
      <label className="crm30-label" htmlFor="copilot-draft">Nội dung phản hồi khách hàng</label>
      <textarea id="copilot-draft" className="crm30-editor motion-content-ready" rows={8} value={draft} readOnly={!canReview || busy || data.status === 'HOLD' || !(reviewable || reapproval)} onChange={event => setDraft(event.target.value)} />
      {dirty && <p className="crm30-helper">Có chỉnh sửa chưa lưu. Nội dung sẽ được gửi kèm khi phê duyệt hoặc từ chối.</p>}
      <section className="copilot-citations" aria-labelledby="copilot-evidence-title">
        <div className="enterprise-section-heading">
          <h3 id="copilot-evidence-title" className="enterprise-icon-title"><BookOpen size={17} aria-hidden="true" /> Bằng chứng và trích dẫn</h3>
          <span className="enterprise-tag">{data.citations.length} nguồn</span>
        </div>
        {data.citations.length === 0 && <p className="crm30-helper">Chưa có trích dẫn.</p>}
        {data.citations.map((item, index) => {
          const outdated = isOutdatedSource(item)
          return (
            <button
              key={`${item.id}-${index}`}
              type="button"
              className="evidence-source-button"
              aria-haspopup="dialog"
              aria-label={`Xem tài liệu nguồn · ${item.document} · Trang ${item.page}${outdated ? ' · Tài liệu đã hết hiệu lực' : ''}`}
              onClick={() => setSelected(item)}
            >
              <FileText size={18} aria-hidden="true" />
              <span>
                <strong>{item.document}</strong>
                <small>{item.id} · Trang {item.page}{item.section ? ` · ${item.section}` : ''}</small>
                {outdated && <span className="kb-source-warning">Tài liệu đã hết hiệu lực</span>}
              </span>
              <ArrowUpRight size={16} aria-hidden="true" />
            </button>
          )
        })}
      </section>
      {data.approval_status === 'REJECTED' && <p className="crm30-reason"><strong>Lý do từ chối:</strong> {data.rejection_reason || 'Chưa có lý do.'}</p>}
      {canReview && data.status !== 'HOLD' && (reviewable || reapproval) && <div className="crm30-actions">
        {reviewable && <button ref={rejectButton} className="crm30-neutral" disabled={busy || !draft.trim()} onClick={() => { setReason(''); setError(''); dialog.current?.removeAttribute('aria-hidden'); dialog.current?.showModal() }}>Từ chối</button>}
        <button className="crm30-approve" disabled={busy || !draft.trim()} onClick={() => void review('approve')}>
          {busy ? <LoaderCircle className="motion-busy-icon" size={16} aria-hidden="true" /> : <Check size={16} aria-hidden="true" />}
          {busy ? 'Đang xử lý…' : reapproval ? 'Duyệt lại' : 'Phê duyệt'}
        </button>
      </div>}
      {data.approval_status === 'APPROVED' && canExport && <button className="primary-button" disabled={busy || Boolean(blocked || exportDenied)} onClick={() => void exportPdf()}><Download size={16} aria-hidden="true" /> Xuất PDF</button>}
      {!canReview && <p className="enterprise-notice"><Info size={17} aria-hidden="true" /> Kỹ sư và quản lý có quyền phê duyệt.</p>}
    </>}
    <dialog ref={dialog} className="copilot-reject-dialog" aria-labelledby="reject-title" onCancel={event => { if (busy) event.preventDefault() }} onClose={() => {
      if (dialog.current?.open) return
      rejectButton.current?.focus()
      if (document.activeElement !== rejectButton.current) heading.current?.focus({ preventScroll: true })
      dialog.current?.setAttribute('aria-hidden', 'true')
    }}>
      <form onSubmit={event => { event.preventDefault(); void review('reject') }}>
        <h2 id="reject-title">Từ chối bản nháp</h2>
        <label htmlFor="copilot-reason">Lý do từ chối</label>
        <textarea id="copilot-reason" autoFocus required maxLength={2000} value={reason} disabled={busy} onChange={event => setReason(event.target.value)} />
        {error && <p role="alert">{error}</p>}
        <div className="crm30-actions"><button type="button" className="crm30-neutral" disabled={busy} onClick={() => dialog.current?.close()}>Hủy</button>
          <button className="crm30-reject-confirm" disabled={busy || !reason.trim()}>
            {busy && <LoaderCircle className="motion-busy-icon" size={16} aria-hidden="true" />}
            {busy ? 'Đang xử lý…' : 'Xác nhận từ chối'}
          </button></div>
      </form>
    </dialog>
    <SourceViewer excerpt={selected} onClose={() => setSelected(null)} illustrative={isCopilotDemo(token)} focusExcerpt />
  </section>
}
