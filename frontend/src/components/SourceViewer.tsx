import { useSettings, useTranslate } from '../preferences/settings'
import { BookOpen, Copy, ShieldAlert, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Link } from 'react-router-dom'
import type { Citation } from '../services/copilotService'
import type { KnowledgeExcerpt } from '../data/knowledge'
import WorkspaceDialog from './WorkspaceDialog'
import '../knowledge.css'

export type DatedKnowledgeExcerpt = Citation

export function displayReference(ref: string) {
  return ref.replace(/(\|\s*)Rev\s+(?=Rev\.?\s)/gi, '$1')
}

export function DocumentVersionLabel() {
  return useSettings().language === 'en' ? 'Document version' : 'Phiên bản tài liệu'
}

export function DocumentVersion({ value }: { value?: string | number | null }) {
  const t = useTranslate()
  // Keep a single original prefix and preserve identifiers such as REV-02 and FW v2.14.
  const version = String(value ?? '').trim()
    .replace(/^(?:(?:rev(?:ision)?|version)\.?\s+)+(?=(?:rev(?:ision)?|version)\.?\s+)/i, '')
  return version || t('Chưa xác định')
}

function SourceDate({ label, value }: { label: string; value?: string }) {
  const t = useTranslate()
  const sourceDate = new Intl.DateTimeFormat(useSettings().language === 'en' ? 'en-GB' : 'vi-VN',
    { dateStyle: 'medium', timeZone: 'Asia/Ho_Chi_Minh' })
  const timestamp = value ? Date.parse(value) : NaN
  return (
    <div>
      <dt>{t(label)}</dt>
      <dd>{Number.isNaN(timestamp) ? t('Chưa có ngày nguồn') : <time dateTime={value}>{sourceDate.format(timestamp)}</time>}</dd>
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

export const validityLabels = {
  current: ['Còn hiệu lực', 'Current'],
  superseded: ['Đã bị thay thế', 'Superseded'],
  withdrawn: ['Đã thu hồi', 'Withdrawn'],
  draft: ['Bản nháp', 'Draft'],
  unknown: ['Chưa rõ hiệu lực', 'Validity unknown'],
} as const

export function sourceValidity(value?: string) {
  const status = value?.trim().toLowerCase()
  return status === 'current' || status === 'superseded' || status === 'withdrawn' || status === 'draft' ? status : 'unknown'
}

export function SourceFreshness({ excerpt, onFollow }: { excerpt: DatedKnowledgeExcerpt; onFollow?: () => void }) {
  const t = useTranslate()
  const english = useSettings().language === 'en'
  const status = sourceValidity(excerpt.status)
  const label = validityLabels[status][english ? 1 : 0]
  const tone = status === 'current' ? 'is-success' : status === 'superseded' || status === 'withdrawn' ? 'kb-outdated' : ''
  return (
    <dl className="kb-source-meta">
      <div><dt>{t("Hiệu lực nguồn")}</dt><dd><span className={`enterprise-tag ${tone}`}>{tone === 'kb-outdated' && <ShieldAlert size={14} aria-hidden />}{label}</span></dd></div>
      {excerpt.effectiveDate && <SourceDate label={english ? 'Effective date' : 'Ngày hiệu lực'} value={excerpt.effectiveDate} />}
      {excerpt.extractedAt && <SourceDate label={t("Ngày trích xuất")} value={excerpt.extractedAt} />}
      {(excerpt.sourceUpdatedAt || (!excerpt.extractedAt && !excerpt.effectiveDate)) &&
        <SourceDate label={t("Ngày cập nhật nguồn")} value={excerpt.sourceUpdatedAt} />}
      {excerpt.supersessionRef?.trim() && (
        <div><dt>{t("Tài liệu thay thế")}</dt><dd><SupersessionLink reference={excerpt.supersessionRef} onFollow={onFollow} /></dd></div>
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

function CopyReference({ value }: { value: string }) {
  const english = useSettings().language === 'en'
  const [result, setResult] = useState<'copied' | 'failed'>()
  async function copy() {
    try {
      await navigator.clipboard.writeText(value)
      setResult('copied')
    } catch {
      setResult('failed')
    }
  }
  return <div className="kb-copy-reference">
    <button type="button" className="secondary-button" onClick={copy} title={value}>
      <Copy size={16} aria-hidden /> {english ? 'Copy reference' : 'Sao chép tham chiếu'}
    </button>
    {result === 'copied' && <span role="status">{english ? 'Copied' : 'Đã sao chép'}</span>}
    {result === 'failed' && <span role="alert">
      {english ? 'Select and copy manually.' : 'Chọn và sao chép thủ công.'} <code>{value}</code>
    </span>}
  </div>
}

export default function SourceViewer({ excerpt, onClose, illustrative = true, focusExcerpt = false }: {
  excerpt: DatedKnowledgeExcerpt | null
  onClose: () => void
  illustrative?: boolean
  focusExcerpt?: boolean
}) {
  const t = useTranslate()
  const passage = useRef<HTMLElement>(null)

  useEffect(() => {
    if (!excerpt || !focusExcerpt) return
    passage.current?.focus({ preventScroll: true })
    passage.current?.scrollIntoView({ block: 'nearest', behavior: 'instant' })
  }, [excerpt, focusExcerpt])

  const originalUrl = excerpt ? originalDocumentUrl(excerpt) : undefined
  const reference = excerpt?.stableRef?.trim() ? displayReference(excerpt.stableRef) : originalUrl ?? excerpt?.id
  const status = sourceValidity(excerpt?.status)

  return createPortal(
    <WorkspaceDialog open={excerpt !== null} labelledBy="source-title" variant="source" onClose={onClose}>
      {excerpt && (
        <div className="kb-dialog-body">
          <header className="enterprise-dialog-heading">
            <span className="enterprise-icon"><BookOpen size={21} aria-hidden="true" /></span>
            <div>
              <small>{t("Tài liệu nguồn ·")} {excerpt.id}</small>
              <h2 id="source-title">{excerpt.document}</h2>
            </div>
            <button type="button" className="enterprise-icon-button" data-initial-focus={!focusExcerpt || undefined} aria-label={t("Đóng trình xem nguồn")} onClick={onClose}>
              <X size={18} aria-hidden="true" />
            </button>
          </header>
          {illustrative && <p className="kb-demo">{t("Dữ liệu minh họa — không phải tài liệu kỹ thuật đã phê duyệt thực tế.")}</p>}
          {(status === 'superseded' || status === 'withdrawn') && (
            <p className="kb-source-warning" role="alert">
              <ShieldAlert size={17} aria-hidden />
              <strong>{t("Tài liệu đã hết hiệu lực")}</strong>
            </p>
          )}
          <div className="workspace-source-layout">
            <aside className="workspace-source-meta" aria-label={t("Thông tin tài liệu nguồn")}>
              <div className="kb-tags">
                <span>{t(excerpt.productLine)}</span>
                {illustrative && <span>{t("Đã phê duyệt · mẫu")}</span>}
              </div>
              <SourceFreshness excerpt={excerpt} onFollow={onClose} />
              <dl className="kb-source-meta">
                <div><dt>{t("Mã hiệu")}</dt><dd>{excerpt.documentCode ?? t('Chưa có thông tin')}</dd></div>
                <div><dt>{t("Số trang")}</dt><dd>{t("Trang")} {excerpt.page}</dd></div>
                <div><dt>{t("Chương mục")}</dt><dd>{excerpt.section ?? t('Chưa có thông tin')}</dd></div>
                <div><dt><DocumentVersionLabel /></dt><dd className="kb-revision"><DocumentVersion value={excerpt.revision} /></dd></div>
              </dl>
            </aside>
            <section ref={passage} tabIndex={focusExcerpt ? -1 : undefined} data-initial-focus={focusExcerpt || undefined} className="kb-source-page" aria-label={t("Đoạn trích nguồn")}>
              <small>{t("ĐOẠN TRÍCH · TRANG")} {excerpt.page}</small>
              <blockquote>{focusExcerpt ? <mark>{excerpt.content}</mark> : excerpt.content}</blockquote>
            </section>
          </div>
          <footer>
            {excerpt.stableRef?.trim() && <span className="subtitle kb-reference">{t(`Tham chiếu tra cứu: ${reference}`)}</span>}
            {originalUrl && <a className="primary-button kb-original-link" href={originalUrl} target="_blank" rel="noopener noreferrer">{t("Mở tài liệu gốc")}</a>}
            {!originalUrl && !excerpt.stableRef && <span className="subtitle">{t('Chưa có liên kết tài liệu gốc.')}</span>}
            {reference && <CopyReference key={reference} value={reference} />}
            <button type="button" className="secondary-button" onClick={onClose}>{t("Đóng")}</button>
          </footer>
        </div>
      )}
    </WorkspaceDialog>, document.body,
  )
}
