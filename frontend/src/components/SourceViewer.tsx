import { BookOpen, X } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import { Link } from 'react-router-dom'
import { isOutdatedSource, type KnowledgeExcerpt } from '../data/knowledge'
import WorkspaceDialog from './WorkspaceDialog'
import '../knowledge.css'

export type DatedKnowledgeExcerpt = KnowledgeExcerpt & {
  extractedAt?: string
  sourceUpdatedAt?: string
}

const sourceDate = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh' })

function SourceDate({ label, value }: { label: string; value?: string }) {
  const timestamp = value ? Date.parse(value) : NaN
  return (
    <div>
      <dt>{label}</dt>
      <dd>{Number.isNaN(timestamp) ? 'Chưa có ngày nguồn' : <time dateTime={value}>{sourceDate.format(timestamp)}</time>}</dd>
    </div>
  )
}

function SupersessionLink({ reference, onFollow }: { reference: string; onFollow?: () => void }) {
  const ref = reference.trim()
  if (!ref) return null
  if (/^(https?:\/\/|\/(?!\/))/i.test(ref)) {
    const url = URL.canParse(ref, window.location.origin) ? new URL(ref, window.location.origin) : undefined
    if (url && ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password) {
      return <a className="text-link" href={url.href} target="_blank" rel="noopener noreferrer">{ref}</a>
    }
  }
  return <Link className="text-link" to={`/knowledge-base?${new URLSearchParams({ ref })}`} onClick={onFollow}>{ref}</Link>
}

export function SourceFreshness({ excerpt, onFollow }: { excerpt: DatedKnowledgeExcerpt; onFollow?: () => void }) {
  const status = excerpt.status?.trim().toLowerCase()
  const label = status === 'current' ? 'Current' : status === 'superseded' ? 'Superseded'
    : status === 'withdrawn' ? 'Withdrawn' : 'Chưa rõ hiệu lực'
  const tone = status === 'current' ? 'is-success' : status === 'superseded' || status === 'withdrawn' ? 'kb-outdated' : ''
  return (
    <dl className="kb-source-meta">
      <div><dt>Hiệu lực nguồn</dt><dd><span className={`enterprise-tag ${tone}`}>{label}</span></dd></div>
      <SourceDate label="Ngày trích xuất" value={excerpt.extractedAt} />
      <SourceDate label="Ngày cập nhật nguồn" value={excerpt.sourceUpdatedAt} />
      {excerpt.supersessionRef?.trim() && (
        <div><dt>Tài liệu thay thế</dt><dd><SupersessionLink reference={excerpt.supersessionRef} onFollow={onFollow} /></dd></div>
      )}
    </dl>
  )
}

function originalDocumentUrl(excerpt: KnowledgeExcerpt) {
  if (!excerpt.deepLink) return undefined
  try {
    const url = new URL(excerpt.deepLink, window.location.origin)
    if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password) return undefined
    if (!url.hash && url.pathname.toLowerCase().endsWith('.pdf')) url.hash = `page=${excerpt.page}`
    return url.href
  } catch {
    return undefined
  }
}

export default function SourceViewer({ excerpt, onClose, illustrative = true, focusExcerpt = false }: {
  excerpt: DatedKnowledgeExcerpt | null
  onClose: () => void
  illustrative?: boolean
  focusExcerpt?: boolean
}) {
  const passage = useRef<HTMLElement>(null)

  useEffect(() => {
    if (!excerpt || !focusExcerpt) return
    passage.current?.focus({ preventScroll: true })
    passage.current?.scrollIntoView({ block: 'nearest', behavior: 'instant' })
  }, [excerpt, focusExcerpt])

  const originalUrl = excerpt ? originalDocumentUrl(excerpt) : undefined

  return createPortal(
    <WorkspaceDialog open={excerpt !== null} labelledBy="source-title" variant="source" onClose={onClose}>
      {excerpt && (
        <div className="kb-dialog-body">
          <header className="enterprise-dialog-heading">
            <span className="enterprise-icon"><BookOpen size={21} aria-hidden="true" /></span>
            <div>
              <small>Tài liệu nguồn · {excerpt.id}</small>
              <h2 id="source-title">{excerpt.document}</h2>
            </div>
            <button type="button" className="enterprise-icon-button" data-initial-focus={!focusExcerpt || undefined} aria-label="Đóng trình xem nguồn" onClick={onClose}>
              <X size={18} aria-hidden="true" />
            </button>
          </header>
          {illustrative && <p className="kb-demo">Dữ liệu minh họa — không phải tài liệu kỹ thuật đã phê duyệt thực tế.</p>}
          {isOutdatedSource(excerpt) && (
            <p className="kb-source-warning">
              <strong>Tài liệu đã hết hiệu lực</strong>
            </p>
          )}
          <div className="workspace-source-layout">
            <aside className="workspace-source-meta" aria-label="Thông tin tài liệu nguồn">
              <div className="kb-tags">
                <span>{excerpt.productLine}</span>
                {illustrative && <span>Đã phê duyệt · mẫu</span>}
              </div>
              <SourceFreshness excerpt={excerpt} onFollow={onClose} />
              <dl className="kb-source-meta">
                <div><dt>Mã hiệu</dt><dd>{excerpt.documentCode ?? 'Chưa có thông tin'}</dd></div>
                <div><dt>Số trang</dt><dd>Trang {excerpt.page}</dd></div>
                <div><dt>Chương mục</dt><dd>{excerpt.section ?? 'Chưa có thông tin'}</dd></div>
                {excerpt.revision && <div><dt>Phiên bản</dt><dd>{excerpt.revision}</dd></div>}
              </dl>
            </aside>
            <section ref={passage} tabIndex={focusExcerpt ? -1 : undefined} data-initial-focus={focusExcerpt || undefined} className="kb-source-page" aria-label="Đoạn trích nguồn">
              <small>ĐOẠN TRÍCH · TRANG {excerpt.page}</small>
              <blockquote>{focusExcerpt ? <mark>{excerpt.content}</mark> : excerpt.content}</blockquote>
            </section>
          </div>
          <footer>
            {originalUrl
              ? <a className="primary-button kb-original-link" href={originalUrl} target="_blank" rel="noopener noreferrer">Mở tài liệu gốc</a>
              : <span className="subtitle">{excerpt.stableRef ? `Tham chiếu tra cứu: ${excerpt.stableRef}` : 'Chưa có liên kết tài liệu gốc.'}</span>}
            <button type="button" className="secondary-button" onClick={onClose}>Đóng</button>
          </footer>
        </div>
      )}
    </WorkspaceDialog>, document.body,
  )
}
