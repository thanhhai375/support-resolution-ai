import { BookOpen, X } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import { isOutdatedSource, type KnowledgeExcerpt } from '../data/knowledge'
import WorkspaceDialog from './WorkspaceDialog'
import '../knowledge.css'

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
  excerpt: KnowledgeExcerpt | null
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
              <dl className="kb-source-meta">
                <div><dt>Mã hiệu</dt><dd>{excerpt.documentCode ?? 'Chưa có thông tin'}</dd></div>
                <div><dt>Số trang</dt><dd>Trang {excerpt.page}</dd></div>
                <div><dt>Chương mục</dt><dd>{excerpt.section ?? 'Chưa có thông tin'}</dd></div>
                {excerpt.supersessionRef && <div><dt>Tài liệu thay thế</dt><dd>{excerpt.supersessionRef}</dd></div>}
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
