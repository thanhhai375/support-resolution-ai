import { useTranslate } from '../preferences/settings'
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { BookOpen, ChevronLeft, ChevronRight, Cpu, FileText, FolderOpen, Info, RotateCcw, Search, Settings } from 'lucide-react'
import { knowledgeExcerpts, normalizeSearch } from '../data/knowledge'
import SourceViewer, { DocumentVersion, DocumentVersionLabel, SourceFreshness, type DatedKnowledgeExcerpt } from '../components/SourceViewer'
import WorkspacePageHeader from '../components/WorkspacePageHeader'
import WorkspaceState from '../components/WorkspaceState'
import { animateEntrance } from '../components/motionEntrance'
import { useAuth } from '../auth/AuthProvider'
import { isCopilotDemo } from '../services/copilotService'
import '../knowledge.css'

const PAGE_SIZE = 12
const productFilters = ['all', 'Motors', 'Drives'] as const
const productCatalog = {
  all: { label: 'Tất cả đoạn trích', icon: FolderOpen },
  Motors: { label: 'Động cơ (Motors)', icon: Settings },
  Drives: { label: 'Biến tần (Drives)', icon: Cpu },
}
type ProductFilter = typeof productFilters[number]
type Passage = DatedKnowledgeExcerpt & { approved?: boolean }
type SourceMetadata = {
  revision?: number | string | null
  version?: number | string | null
  doc_version?: number | string | null
  passage_key?: string | null
  effective_status?: string | null
  extracted_at?: string | null
  extraction_time?: string | null
  source_updated_at?: string | null
  updated_at?: string | null
}
type PassageCounts = Partial<Record<ProductFilter, number>>

function documentRevision(citation: SourceMetadata, metadata?: SourceMetadata) {
  // The catalog supplies v1.0 by default, even for CSV passages with only metadata.revision.
  const explicit = [citation.revision, metadata?.revision, metadata?.version, metadata?.doc_version]
    .find(value => value != null && String(value).trim() !== '')
  if (explicit != null) return String(explicit)
  if (metadata && citation.version === 'v1.0') return undefined
  return citation.version?.toString()
}

const demoCounts: PassageCounts = {
  all: knowledgeExcerpts.length,
  Motors: knowledgeExcerpts.filter(item => item.productLine === 'Motors').length,
  Drives: knowledgeExcerpts.filter(item => item.productLine === 'Drives').length,
}

async function fetchPassages(search: URLSearchParams, token: string, signal: AbortSignal) {
  const base = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')
  const response = await fetch(`${base}/api/knowledge/passages?${search}`, {
    headers: { Authorization: `Bearer ${token}` },
    signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]),
  })
  if (!response.ok) throw new Error(`Không thể tải kho tri thức (HTTP ${response.status}).`)

  const data = await response.json() as {
    total: number
    items: { id: string; product_code: string | null; passage_content: string; is_approved?: boolean; metadata?: SourceMetadata; citation: {
      document_title: string; document_code?: string; page_number: number; section?: string;
      status?: string; deep_link?: string; stable_ref?: string; supersession_ref?: string
    } & SourceMetadata }[]
  }
  if (!Number.isSafeInteger(data?.total) || data.total < 0) {
    throw new Error('Số lượng đoạn trích từ máy chủ không hợp lệ.')
  }
  return data
}

async function fetchReplacement(reference: string, requestedPage: number, token: string, signal: AbortSignal) {
  // The catalog's text search does not index the passage_key stored in metadata.
  const size = 100
  const key = reference.toLowerCase()
  for (let page = 0; ; page++) {
    const search = new URLSearchParams({ page: String(page), size: String(size) })
    const { items, total } = await fetchPassages(search, token, signal)
    const found = items.find(item =>
      [item.metadata?.passage_key, item.citation.stable_ref, item.id].some(value =>
        typeof value === 'string' && value.toLowerCase() === key,
      ),
    )
    if (found) return { items: requestedPage === 1 ? [found] : [], total: 1 }
    if ((page + 1) * size >= total || !items.length) {
      return fetchPassages(new URLSearchParams({
        q: reference, page: String(requestedPage - 1), size: String(PAGE_SIZE),
      }), token, signal)
    }
  }
}

export default function KnowledgeBase() {
  const { token } = useAuth()
  return <KnowledgeLibrary key={token} token={token} demo={isCopilotDemo(token)} />
}

function KnowledgeLibrary({ token, demo }: { token: string | null; demo: boolean }) {
  const t = useTranslate()
  const [params, setParams] = useSearchParams()
  const reference = params.get('ref')
  const query = reference ?? params.get('search') ?? ''
  const product = productFilters.find(filter => filter === params.get('product')) ?? 'all'
  const requestedPage = Number(params.get('page') ?? 1)
  const page = Number.isSafeInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1
  function setQuery(value: string) { setParams({ search: value, product }, { replace: true }) }
  function setProduct(value: string) { setParams({ search: query, product: value }) }
  function setPage(value: number) {
    setParams(reference ? { ref: reference, page: String(value) } : { search: query, product, page: String(value) })
  }
  const [selected, setSelected] = useState<DatedKnowledgeExcerpt | null>(null)
  const [remote, setRemote] = useState<{ items: Passage[]; total: number } | null>(null)
  const [error, setError] = useState('')
  const [catalogSeed, setCatalogSeed] = useState<PassageCounts | null>(null)
  const [catalogCounts, setCatalogCounts] = useState<PassageCounts | null>(null)

  useEffect(() => {
    if (demo || !token) return
    const controller = new AbortController()
    setRemote(null)
    setError('')
    setSelected(null)
    const search = new URLSearchParams({ page: String(page - 1), size: String(PAGE_SIZE) })
    if (query.trim()) search.set('q', query.trim())
    if (product !== 'all') search.set('product', product)
    const request = reference
      ? fetchReplacement(reference, page, token, controller.signal)
      : fetchPassages(search, token, controller.signal)
    request.then(data => {
      if (controller.signal.aborted) return
      const items: Passage[] = data.items.map(({ id, citation, product_code, passage_content, is_approved, metadata }) => ({
        id, title: citation.section ?? citation.document_title, section: citation.section,
        document: citation.document_title, documentCode: citation.document_code, page: citation.page_number,
        revision: documentRevision(citation, metadata), content: passage_content, deepLink: citation.deep_link,
        status: metadata?.effective_status ?? citation.status,
        extractedAt: citation.extracted_at ?? citation.extraction_time ?? metadata?.extracted_at ?? metadata?.extraction_time ?? undefined,
        sourceUpdatedAt: citation.source_updated_at ?? citation.updated_at ?? metadata?.source_updated_at ?? metadata?.updated_at ?? undefined,
        stableRef: citation.stable_ref, supersessionRef: citation.supersession_ref,
        productLine: product_code?.toUpperCase() === 'MOTORS' ? 'Motors' : product_code?.toUpperCase() === 'DRIVES' ? 'Drives' : 'Chưa xác định',
        approved: is_approved,
      }))
      setRemote({ items, total: data.total })
      setCatalogSeed(current => current ?? (query.trim() ? {} : { [product]: data.total }))
    }).catch((cause: unknown) => {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Không thể tải kho tri thức.')
    })
    return () => controller.abort()
  }, [demo, token, page, query, product, reference])

  useEffect(() => {
    if (demo || !token || !catalogSeed) return
    const controller = new AbortController()
    const missingCounts = productFilters.filter(filter => catalogSeed[filter] === undefined)

    // The first list request initializes the catalog on installations with an empty knowledge table.
    void Promise.allSettled(missingCounts.map(async filter => {
      const search = new URLSearchParams({ page: '0', size: '1' })
      if (filter !== 'all') search.set('product', filter)
      const data = await fetchPassages(search, token, controller.signal)
      return { [filter]: data.total }
    })).then(results => {
      if (controller.signal.aborted) return
      const counts = { ...catalogSeed }
      for (const result of results) {
        if (result.status === 'fulfilled') Object.assign(counts, result.value)
      }
      setCatalogCounts(counts)
    })
    return () => controller.abort()
  }, [demo, token, catalogSeed])
  const results = useMemo(() => {
    const terms = normalizeSearch(query).trim().split(/\s+/).filter(Boolean)
    return knowledgeExcerpts.filter(item => (product === 'all' || item.productLine === product) && terms.every(term => normalizeSearch(`${item.id} ${item.title} ${item.document} ${item.content}`).includes(term)))
  }, [query, product])
  const total = demo ? results.length : remote?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const currentPage = Math.min(page, pages)
  const start = (currentPage - 1) * PAGE_SIZE
  const visibleItems: Passage[] = demo ? results.slice(start, start + PAGE_SIZE) : remote?.items ?? []
  const grid = useRef<HTMLDivElement>(null)
  const cardsEntered = useRef(false)
  const hasCards = visibleItems.length > 0

  useLayoutEffect(() => {
    const content = grid.current
    if (!hasCards || !content || cardsEntered.current) return
    const cleanup = animateEntrance(content.children, content)
    const frame = requestAnimationFrame(() => { cardsEntered.current = true })
    return () => {
      cancelAnimationFrame(frame)
      cleanup()
    }
  }, [hasCards])
  useEffect(() => {
    if (!demo && remote && page > pages) setParams(params => {
      const next = new URLSearchParams(params)
      next.set('page', String(pages))
      return next
    }, { replace: true })
  }, [demo, remote, page, pages, setParams])
  const counts = demo ? demoCounts : catalogCounts ?? catalogSeed
  const statsLoading = !demo && !catalogCounts && !error
  const formatCount = (filter: ProductFilter) => counts?.[filter]?.toLocaleString('vi-VN') ?? '—'

  return (
    <div className="enterprise-page knowledge-page workspace-page">
      <WorkspacePageHeader title={t("Kho tri thức kỹ thuật")} description={t("Tra cứu đoạn trích và đối chiếu tài liệu nguồn.")} icon={BookOpen}>
        <label className="field-label kb-header-search">
          {t("Tìm đoạn trích")}
          <span className="workspace-search">
            <Search size={19} aria-hidden="true" />
            <input type="search" placeholder={t("Tìm nội dung, tên hoặc mã tài liệu…")} value={query} onChange={event => setQuery(event.target.value)} />
          </span>
        </label>
      </WorkspacePageHeader>
      {demo && <p className="enterprise-notice" role="note"><Info size={18} aria-hidden="true" /> {t("Các đoạn trích dưới đây thuộc bộ dữ liệu minh họa.")}</p>}

      <div className="workspace-rail-layout">
        <aside className="panel kb-catalog" aria-labelledby="kb-catalog-title">
          <h2 id="kb-catalog-title" className="enterprise-icon-title"><FolderOpen size={19} aria-hidden="true" /> {t("Danh mục tài liệu")}</h2>
          <div className="kb-catalog-list" role="group" aria-label={t("Dòng sản phẩm")} aria-busy={statsLoading}>
            {productFilters.map(filter => {
              const { label, icon: Icon } = productCatalog[filter]
              return <button key={filter} type="button" aria-pressed={product === filter} onClick={() => setProduct(filter)}>
                <Icon size={17} aria-hidden="true" /><span>{t(label)}</span><span className="enterprise-tag">{formatCount(filter)}</span>
              </button>
            })}
          </div>
          <button type="button" className="secondary-button" disabled={!query && product === 'all' && page === 1} onClick={() => setParams({})}>
            <RotateCcw size={16} aria-hidden="true" /> {t("Xóa bộ lọc")}
          </button>
        </aside>

        <section className="panel kb-results workspace-data-card" aria-labelledby="kb-results-title">
          <div className="workspace-card-heading">
            <h2 id="kb-results-title">{t("Danh sách đoạn trích")}</h2>
            {(demo || remote) && (
              <p role="status" className="subtitle">{total} {t("đoạn trích · Hiển thị")} {total ? `${start + 1}–${Math.min(start + PAGE_SIZE, total)}` : '0'} / {total}</p>
            )}
          </div>
          {error && <WorkspaceState status="error" title={t("Không tải được kho tri thức")} description={t(error)} />}
          {!demo && !remote && !error && <WorkspaceState status="loading" title={t("Đang tải kho tri thức…")} />}
          {visibleItems.length > 0 && (
            <div ref={grid} className="kb-passage-list">
              {visibleItems.map(item => <PassageCard key={item.id} item={item} demo={demo} onOpen={() => setSelected(item)} />)}
            </div>
          )}
          {(demo || remote) && total === 0 && (
            <div className="panel kb-empty">
              <Search size={22} aria-hidden="true" />
              <h3>{t("Không tìm thấy đoạn trích")}</h3>
              <p className="subtitle">{t("Thử từ khóa khác hoặc xóa bộ lọc sản phẩm.")}</p>
            </div>
          )}
          {total > 0 && (
            <nav className="kb-pagination" aria-label={t("Phân trang tri thức")}>
              <button type="button" className="secondary-button" disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}>
                <ChevronLeft size={17} aria-hidden="true" /> {t("Trang trước")}
              </button>
              <span className="enterprise-tag">{t("Trang")} {currentPage} / {pages}</span>
              <button type="button" className="secondary-button" disabled={currentPage === pages} onClick={() => setPage(currentPage + 1)}>
                {t("Trang sau")} <ChevronRight size={17} aria-hidden="true" />
              </button>
            </nav>
          )}
        </section>
      </div>
      <SourceViewer excerpt={selected} onClose={() => setSelected(null)} illustrative={demo} />
    </div>
  )
}

function PassageCard({ item, demo, onOpen }: { item: Passage; demo: boolean; onOpen: () => void }) {
  const t = useTranslate()
  const approved = demo || item.approved === true
  const approval = approved ? (demo ? 'Đã phê duyệt · mẫu' : 'Đã phê duyệt')
    : item.approved === false ? 'Chưa phê duyệt' : 'Chưa có trạng thái phê duyệt'

  return (
    <article className="kb-passage-row">
      <header className="kb-passage-title">
        <span className="enterprise-icon"><FileText size={21} aria-hidden="true" /></span>
        <div>
          <small className="kb-card-code">{item.documentCode || t('Chưa có mã tài liệu')}</small>
          <h3>{item.title}</h3>
          <p className="kb-card-excerpt">{item.content}</p>
          {item.document !== item.title && <p className="kb-card-document">{item.document}</p>}
        </div>
      </header>
      <div className="kb-passage-metadata">
        <div className="kb-card-tags">
          <span className="enterprise-tag">{item.productLine}</span>
          <span className={`enterprise-tag${approved ? ' is-success' : ''}`}>{t(approval)}</span>
        </div>
        <SourceFreshness excerpt={item} />
      </div>
      <footer className="kb-passage-actions">
        <p className="subtitle">{t("Trang")} {item.page} · <DocumentVersionLabel /> · <DocumentVersion value={item.revision} /></p>
        <button type="button" className="secondary-button" aria-label={t(`Xem nguồn ${demo ? item.id : item.documentCode || item.title}`)} onClick={onOpen}>
          <BookOpen size={16} aria-hidden="true" /> {t("Xem nguồn")}
        </button>
      </footer>
    </article>
  )
}
