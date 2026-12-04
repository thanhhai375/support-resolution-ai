import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { knowledgeExcerpts, normalizeSearch } from '../data/knowledge'
import type { KnowledgeExcerpt } from '../data/knowledge'
import SourceViewer from '../components/SourceViewer'
import { useAuth } from '../auth/AuthProvider'
import { isCopilotDemo } from '../services/copilotService'
import '../knowledge.css'
const PAGE_SIZE = 12

interface KnowledgePassageResponse {
  total: number
  items: {
    id: string
    product_code: string | null
    product_name: string | null
    passage_content: string
    citation: {
      document_title: string
      document_code: string | null
      section: string
      page_number: number
      version: string
      status: string | null
      deep_link: string | null
      stable_ref: string | null
      supersession_ref: string | null
    }
  }[]
}

function toExcerpt(passage: KnowledgePassageResponse['items'][number]): KnowledgeExcerpt {
  const { id, product_code, product_name, passage_content, citation } = passage
  const code = product_code?.toLowerCase()
  const name = product_name?.toLowerCase()
  const productLine = code === 'motors' || name?.includes('motor') ? 'Motors'
    : code === 'drives' || name?.includes('drive') ? 'Drives' : 'Chưa xác định'
  return {
    id,
    productLine,
    title: citation.section || citation.document_title,
    document: citation.document_title,
    documentCode: citation.document_code ?? undefined,
    section: citation.section,
    page: citation.page_number,
    revision: citation.version,
    content: passage_content,
    status: citation.status ?? undefined,
    deepLink: citation.deep_link ?? undefined,
    stableRef: citation.stable_ref ?? undefined,
    supersessionRef: citation.supersession_ref ?? undefined,
  }
}

export default function KnowledgeBase() {
  const { token } = useAuth()
  const demo = isCopilotDemo(token)
  const [params, setParams] = useSearchParams()
  const query = params.get('search') ?? ''
  const product = ['Motors', 'Drives'].includes(params.get('product') ?? '') ? params.get('product')! : 'all'
  const requestedPage = Number(params.get('page') ?? 1)
  const page = Number.isSafeInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1
  function setQuery(value: string) { setParams({ search: value, product }, { replace: true }) }
  function setProduct(value: string) { setParams({ search: query, product: value }) }
  function setPage(value: number) { setParams({ search: query, product, page: String(value) }) }
  const [selected, setSelected] = useState<KnowledgeExcerpt | null>(null)
  const [remote, setRemote] = useState<{ items: KnowledgeExcerpt[]; total: number } | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    if (demo || !token) return
    const controller = new AbortController()
    setRemote(null)
    setError('')
    setSelected(null)
    const base = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')
    const search = new URLSearchParams({ page: String(page - 1), size: String(PAGE_SIZE) })
    if (query.trim()) search.set('q', query.trim())
    if (product !== 'all') search.set('product', product)
    fetch(`${base}/api/knowledge/passages?${search}`, {
      headers: { Authorization: `Bearer ${token}` },
      signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]),
    }).then(async response => {
      if (!response.ok) throw new Error(`Không thể tải kho tri thức (HTTP ${response.status}).`)
      const data = await response.json() as KnowledgePassageResponse
      if (!controller.signal.aborted) setRemote({ items: data.items.map(toExcerpt), total: data.total })
    }).catch((cause: unknown) => {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Không thể tải kho tri thức.')
    })
    return () => controller.abort()
  }, [demo, token, page, query, product])
  const results = useMemo(() => {
    if (!demo) return []
    const terms = normalizeSearch(query).trim().split(/\s+/).filter(Boolean)
    return knowledgeExcerpts.filter(item => (product === 'all' || item.productLine === product) && terms.every(term => normalizeSearch(`${item.id} ${item.title} ${item.document} ${item.content}`).includes(term)))
  }, [demo, query, product])
  const total = demo ? results.length : remote?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const currentPage = Math.min(page, pages)
  const start = (currentPage - 1) * PAGE_SIZE
  const visibleItems = demo ? results.slice(start, start + PAGE_SIZE) : remote?.items ?? []
  useEffect(() => {
    if (!demo && remote && page > pages) setParams(params => {
      const next = new URLSearchParams(params)
      next.set('page', String(pages))
      return next
    }, { replace: true })
  }, [demo, remote, page, pages, setParams])
  return <>
    <div className="page-title-row"><div><h1>Kho tri thức kỹ thuật</h1><p className="subtitle">Tra cứu đoạn trích và đối chiếu tài liệu nguồn · REV 01 / WP 03</p></div></div>
    {demo && <p className="kb-demo">Bộ dữ liệu minh họa: 300 đoạn trích mô phỏng trạng thái đã phê duyệt.</p>}
    <section className="panel kb-toolbar" aria-label="Bộ lọc tri thức">
      <label className="search-box"><input type="search" aria-label="Tìm đoạn trích" placeholder="Tìm nội dung, tên tài liệu, mã KB…" value={query} onChange={event => setQuery(event.target.value)} /></label>
      <label className="field-label">Dòng sản phẩm<select value={product} onChange={event => setProduct(event.target.value)}><option value="all">Tất cả sản phẩm</option><option value="Motors">Motors</option><option value="Drives">Drives</option></select></label>
      <button className="secondary-button" onClick={() => setParams({})}>Xóa bộ lọc</button>
    </section>
    {error && <p role="alert">{error}</p>}
    <p role="status" className="subtitle">{!demo && !remote && !error ? 'Đang tải kho tri thức…' : `${total} đoạn trích · ${total ? `${start + 1}–${Math.min(start + PAGE_SIZE, total)}` : '0'} / ${total}`}</p>
    {visibleItems.length ? <div className="kb-grid">{visibleItems.map(item => <article className="panel kb-card" key={item.id}>
      <div className="kb-tags"><span>{item.productLine}</span><span>{demo ? 'Đã phê duyệt · mẫu' : 'Đã phê duyệt'}</span></div><small>{item.documentCode ?? item.id} · {item.revision}</small><h2>{item.title}</h2><p>{item.content}</p><div className="subtitle">{item.document} · Trang {item.page}</div><button className="secondary-button" onClick={() => setSelected(item)}>Xem nguồn {demo ? item.id : item.documentCode ?? item.id}</button>
    </article>)}</div> : (demo || remote?.total === 0) && <section className="panel kb-empty"><h2>Không tìm thấy đoạn trích</h2><p>Thử từ khóa khác hoặc xóa bộ lọc sản phẩm.</p></section>}
    {total > 0 && <nav className="kb-pagination" aria-label="Phân trang tri thức"><button className="secondary-button" disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}>Trang trước</button><span>Trang {currentPage} / {pages}</span><button className="secondary-button" disabled={currentPage === pages} onClick={() => setPage(currentPage + 1)}>Trang sau</button></nav>}
    <SourceViewer excerpt={selected} onClose={() => setSelected(null)} illustrative={demo} />
  </>
}
