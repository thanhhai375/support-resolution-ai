import { useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import { isOutdatedSource, type KnowledgeExcerpt } from '../data/knowledge'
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
  const dialog = useRef<HTMLDialogElement>(null)
  const passage = useRef<HTMLElement>(null)
  useEffect(() => {
    if (!excerpt) return
    const previous = document.activeElement as HTMLElement | null
    const element = dialog.current
    element?.showModal()
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    if (focusExcerpt) {
      passage.current?.focus({ preventScroll: true })
      passage.current?.scrollIntoView({ block: 'center' })
    }
    return () => { element?.close(); document.body.style.overflow = overflow; previous?.focus() }
  }, [excerpt, focusExcerpt])
  if (!excerpt) return null
  const originalUrl = originalDocumentUrl(excerpt)
  return createPortal(<dialog ref={dialog} className="kb-dialog" aria-labelledby="source-title" onCancel={event => { event.preventDefault(); onClose() }} onClick={event => { if (event.target !== event.currentTarget) return
    const bounds = event.currentTarget.getBoundingClientRect()
    if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) onClose() }}>
    <div className="kb-dialog-body"><header><div><small>{illustrative ? excerpt.id : 'Tài liệu nguồn'}</small><h2 id="source-title">{excerpt.document}</h2></div><button className="secondary-button" autoFocus aria-label="Đóng Source Viewer" onClick={onClose}>✕</button></header>
      {illustrative && <p className="kb-demo">Dữ liệu minh họa — không phải tài liệu kỹ thuật đã phê duyệt thực tế.</p>}
      {isOutdatedSource(excerpt) && <p className="kb-source-warning">
        <strong>Tài liệu đã hết hiệu lực</strong>
        {excerpt.supersessionRef && <span>Tài liệu thay thế: {excerpt.supersessionRef}</span>}
      </p>}
      <dl className="kb-source-meta">
        <div><dt>Mã hiệu</dt><dd>{excerpt.documentCode ?? 'Chưa có thông tin'}</dd></div>
        <div><dt>Số trang</dt><dd>Trang {excerpt.page}</dd></div>
        <div><dt>Chương mục</dt><dd>{excerpt.section ?? 'Chưa có thông tin'}</dd></div>
        {excerpt.revision && <div><dt>Phiên bản</dt><dd>{excerpt.revision}</dd></div>}
      </dl>
      <section ref={passage} tabIndex={focusExcerpt ? -1 : undefined} className="kb-source-page" aria-label="Đoạn trích nguồn">
        <small>ĐOẠN TRÍCH · TRANG {excerpt.page}</small>
        <blockquote>{focusExcerpt ? <mark>{excerpt.content}</mark> : excerpt.content}</blockquote>
      </section>
      <footer>
        {originalUrl
          ? <a className="primary-button kb-original-link" href={originalUrl} target="_blank" rel="noopener noreferrer">Mở tài liệu gốc</a>
          : <span className="subtitle">{excerpt.stableRef ? `Tham chiếu tra cứu: ${excerpt.stableRef}` : 'Chưa có liên kết tài liệu gốc.'}</span>}
        <button className="secondary-button" onClick={onClose}>Đóng</button>
      </footer>
    </div></dialog>, document.body)
}
