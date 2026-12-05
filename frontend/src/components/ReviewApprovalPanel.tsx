import { ArrowUpRight, BookOpen, Check, ClipboardList, Download, FileText, Info, LoaderCircle, ShieldAlert, Sparkles } from 'lucide-react'
import { createDemoToken, DEMO_EMAIL, DEMO_PASSWORD } from '../auth/demo'
import type { UserRole } from '../auth/token'
import { useEffect, useRef, useState } from 'react'
import type { Ticket } from '../types/ticket'
import { useAuth } from '../auth/AuthProvider'
import { exportCopilotPdf, getCopilot, isCopilotDemo, printDemoCopilotPdf, reviewCopilot, type CopilotDraft } from '../services/copilotService'
import SourceViewer from './SourceViewer'
import WorkspaceState from './WorkspaceState'
import { isOutdatedSource, type KnowledgeExcerpt } from '../data/knowledge'
import './ReviewApprovalPanel.css'

const intentLabels: Record<string, string> = {
  DOCUMENT_REQUEST: 'Yêu cầu tài liệu',
  SERVICE_PROGRESS: 'Tiến độ dịch vụ',
  TECHNICAL_ESCALATION: 'Chuyển tuyến kỹ thuật',
}

export default function ReviewApprovalPanel({ ticket, onApproved }: { ticket: Ticket; onApproved: () => void }) {
  const { role, token, signIn } = useAuth()
  const canReview = role === 'ENGINEER' || role === 'MANAGER'
  const demo = isCopilotDemo(token)
  const canExport = demo ? canReview : role === 'STAFF' || role === 'ENGINEER' || role === 'ADMIN'
  const ticketFinal = !isCopilotDemo(token) && ['RESOLVED', 'CLOSED', 'AI_SOLVED'].includes(ticket.status)
  const [data, setData] = useState<CopilotDraft | null>(null)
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
  useEffect(() => {
    const request = ++version.current
    setLoading(true); setGenerating(false); setBusy(false); setData(null); setDraft(''); setError(''); setSelected(null); setReason('')
    dialog.current?.close()
    getCopilot(ticket, token).then(value => {
      if (request === version.current) { setData(value); setDraft(value?.draft ?? '') }
    }).catch((cause: unknown) => {
      if (request === version.current) setError(cause instanceof Error ? cause.message : 'Không thể tải bản nháp.')
    }).finally(() => { if (request === version.current) setLoading(false) })
    return () => { version.current++ }
  }, [ticket.id, ticket.backendId, ticket.productId, ticket.description, ticket.title, token, retry]) // Reload only when the ticket/session changes.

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
    if (!data || busy || !canReview || ticketFinal || data.status === 'HOLD' || data.approval_status !== 'PENDING' || !draft.trim() || (action === 'reject' && !reason.trim())) return
    const request = version.current
    setBusy(true); setError('')
    try {
      const updated = await reviewCopilot(ticket, token, data, action, draft, reason.trim())
      if (request !== version.current) return
      setData(updated); setDraft(updated.draft)
      if (action === 'approve' && !isCopilotDemo(token)) onApproved()
      dialog.current?.close(); rejectButton.current?.focus()
    } catch (cause) {
      if (request === version.current) setError(cause instanceof Error ? cause.message : 'Không thể cập nhật phê duyệt.')
    } finally { if (request === version.current) setBusy(false) }
  }
  async function exportPdf() {
    if (!data || data.approval_status !== 'APPROVED' || busy || !canExport) return
    const request = version.current
    setBusy(true); setError('')
    try {
      if (demo) printDemoCopilotPdf(ticket, token, data)
      else await exportCopilotPdf(ticket, token, data)
    } catch (cause) {
      if (request === version.current) setError(cause instanceof Error ? cause.message : 'Không thể xuất PDF.')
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
      <div className="copilot-intent"><span>Loại yêu cầu</span><strong>{intentLabels[data.intent] ?? data.intent}</strong></div>
      {data.is_hazard_escalated && <p role="alert" className="enterprise-notice is-error"><ShieldAlert size={18} aria-hidden="true" /> Cảnh báo an toàn: cần chuyển xử lý chuyên trách.</p>}
      {data.missing_facts && data.missing_facts.length > 0 && <div className="copilot-facts"><strong className="enterprise-icon-title"><ClipboardList size={16} aria-hidden="true" /> Thông tin AI cần bổ sung</strong><ul>{data.missing_facts.map((fact, index) => <li key={index}>{fact}</li>)}</ul></div>}
      {data.status === 'HOLD' && <p role="alert" className="enterprise-notice is-error"><ShieldAlert size={18} aria-hidden="true" /> {data.hold_reason || 'Cần kỹ thuật viên kiểm tra trước khi tiếp tục.'}</p>}
      {isCopilotDemo(token) && <p className="crm30-helper">Dữ liệu demo. Phê duyệt được giữ trong phiên chạy; xuất PDF mở hộp thoại in, chọn Lưu dưới dạng PDF.</p>}
      <label className="crm30-label" htmlFor="copilot-draft">Nội dung phản hồi khách hàng</label>
      <textarea id="copilot-draft" className="crm30-editor motion-content-ready" rows={8} value={draft} readOnly={!canReview || busy || ticketFinal || data.status === 'HOLD' || data.approval_status !== 'PENDING'} onChange={event => setDraft(event.target.value)} />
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
      {canReview && !ticketFinal && data.status !== 'HOLD' && data.approval_status === 'PENDING' && <div className="crm30-actions">
        <button ref={rejectButton} className="crm30-neutral" disabled={busy || !draft.trim()} onClick={() => { setReason(''); setError(''); dialog.current?.removeAttribute('aria-hidden'); dialog.current?.showModal() }}>Từ chối</button>
        <button className="crm30-approve" disabled={busy || !draft.trim()} onClick={() => void review('approve')}>
          {busy ? <LoaderCircle className="motion-busy-icon" size={16} aria-hidden="true" /> : <Check size={16} aria-hidden="true" />}
          {busy ? 'Đang xử lý…' : 'Phê duyệt'}
        </button>
      </div>}
      {data.approval_status === 'APPROVED' && canExport && <button className="primary-button" disabled={busy} onClick={() => void exportPdf()}><Download size={16} aria-hidden="true" /> Xuất PDF</button>}
      {!canReview && <p className="enterprise-notice"><Info size={17} aria-hidden="true" /> Tài khoản của bạn có quyền xem. Kỹ sư và quản lý có quyền phê duyệt.</p>}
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
