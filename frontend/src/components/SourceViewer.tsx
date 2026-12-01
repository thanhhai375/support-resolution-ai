import { BookOpen, FileText, X } from 'lucide-react'
import { createPortal } from 'react-dom'
import type { KnowledgeExcerpt } from '../data/knowledge'
import WorkspaceDialog from './WorkspaceDialog'
import '../knowledge.css'
export default function SourceViewer({ excerpt, onClose, illustrative = true }: { excerpt: KnowledgeExcerpt | null; onClose: () => void; illustrative?: boolean }) {
  return createPortal(
    <WorkspaceDialog open={excerpt !== null} labelledBy="source-title" variant="source" onClose={onClose}>
    {excerpt && <div className="kb-dialog-body">
      <header className="enterprise-dialog-heading">
        <span className="enterprise-icon"><BookOpen size={21} aria-hidden="true" /></span>
        <div><small>Tài liệu nguồn · {excerpt.id}</small><h2 id="source-title">{excerpt.title}</h2></div>
        <button className="enterprise-icon-button" data-initial-focus aria-label="Đóng trình xem nguồn" onClick={onClose}><X size={18} aria-hidden="true" /></button>
      </header>
      {illustrative && <p className="kb-demo">Dữ liệu minh họa — không phải tài liệu kỹ thuật đã phê duyệt thực tế.</p>}
      <div className="kb-tags"><span>{excerpt.productLine}</span><span>{excerpt.revision}</span>{illustrative && <span>Đã phê duyệt · mẫu</span>}</div>
      <p className="enterprise-inline kb-source-document"><FileText size={16} aria-hidden="true" /> {excerpt.document} · Trang {excerpt.page}</p><section className="kb-source-page" aria-label="Đoạn trích nguồn"><small>ĐOẠN TRÍCH · TRANG {excerpt.page}</small><blockquote>{excerpt.content}</blockquote></section>
      <footer><span className="subtitle">Hiển thị đoạn trích; chưa có file PDF gốc.</span><button className="primary-button" onClick={onClose}>Đóng</button></footer>
    </div>}
    </WorkspaceDialog>, document.body,
  )
}
