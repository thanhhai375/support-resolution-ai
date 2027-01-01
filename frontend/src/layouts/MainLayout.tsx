import { useSettings, useTranslate } from '../preferences/settings'
import AccountMenu from '../preferences/AccountMenu'
import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { CircleHelp, Database, BookOpen, House, BarChart3, Cpu, Layers3, Users, LogOut, Menu, Search, Ticket as TicketIcon, X } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import { useDashboardSummary } from '../context/DashboardSummaryProvider'
import { useTickets } from '../context/TicketsProvider'
import WorkspaceDialog from '../components/WorkspaceDialog'
import MotionPresence from '../components/MotionPresence'
import { animateEntrance } from '../components/motionEntrance'
import songNhatLogo from '../assets/songnhat/songnhat-logo.png'


const roleLabels = {
  STAFF: 'Nhân viên hỗ trợ',
  ENGINEER: 'Kỹ sư',
  MANAGER: 'Người quản trị tri thức',
  ADMIN: 'Quản trị viên',
}
const navigation = [
  {
    to: '/dashboard',
    label: 'Tổng quan',
    accessibleLabel: 'Live Dashboard',
    icon: House,
    roles: ['STAFF', 'ENGINEER', 'MANAGER', 'ADMIN'],
  },
  {
    to: '/tickets',
    label: 'Danh sách ticket',
    accessibleLabel: 'Ticket Feed',
    icon: TicketIcon,
    roles: ['STAFF', 'ENGINEER', 'MANAGER', 'ADMIN'],
  },
  {
    to: '/ingestion',
    label: 'Nạp dữ liệu CSV',
    accessibleLabel: 'Nạp dữ liệu CSV',
    icon: Database,
    roles: ['MANAGER', 'ADMIN'],
  },
  {
    to: '/knowledge-base',
    label: 'Kho tri thức',
    accessibleLabel: 'Knowledge Base',
    icon: BookOpen,
    roles: ['STAFF', 'ENGINEER', 'MANAGER', 'ADMIN'],
  },
  {
    to: '/analytics',
    label: 'Báo cáo & thống kê',
    accessibleLabel: 'Analytics',
    icon: BarChart3,
    roles: ['MANAGER', 'ADMIN'],
  },
  {
    to: '/ai-settings',
    label: 'Cấu hình AI',
    accessibleLabel: 'AI Settings',
    icon: Cpu,
    roles: ['MANAGER', 'ADMIN'],
  },
  {
    to: '/user-management',
    label: 'Quản trị người dùng',
    accessibleLabel: 'User Management',
    icon: Users,
    roles: ['ADMIN'],
  },
]

const routeMotionGroups = [
  '.enterprise-page > .page-title-row',
  ':is(.dashboard-stats, .kb-stats, .user-stats-grid) > *',
  '.enterprise-settings > .stats-grid > *',
  '.enterprise-settings-grid > .panel',
  ':is(.dashboard-panels, .analytics-grid) > section > .enterprise-section-heading',
  '.rfp-kpi-section > .enterprise-section-heading',
  '.rfp-kpi-grid > .stat-card',
  '.analytics-response',
  '.ticket-feed > :is(.enterprise-section-heading, .table-toolbar, .table-scroll)',
  '.user-table-panel > :is(.enterprise-section-heading, .user-table-toolbar)',
  '.kb-toolbar',
  '.kb-results > .enterprise-section-heading',
  '.ticket-breadcrumb',
  '.enterprise-detail > .ticket-detail-heading.detail-skeleton',
].join(', ')

function finishSearch(event: ReactKeyboardEvent<HTMLDivElement>) {
  if (event.key !== 'Enter' || event.defaultPrevented || event.nativeEvent.isComposing ||
    event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
  const input = event.target
  if (input instanceof HTMLInputElement && input.matches('.workspace-search > input, .top-search > input')) {
    input.blur()
  }
}

export default function MainLayout() {
  const t = useTranslate()
  const { displayName, role, signOut } = useAuth()
  const { batchLabel, batchStatus } = useDashboardSummary()
  const english = useSettings().language === 'en'
  const topbarBatchLabel = t(batchStatus === 'unauthorized' ? 'Phiên đăng nhập hết hiệu lực' : batchLabel)
  const batchTooltip = batchStatus === 'fresh'
    ? (english ? 'The latest batch is up to date.' : 'Dữ liệu Batch gần nhất còn mới.')
    : batchStatus === 'stale'
      ? (english ? 'The latest batch is overdue for an update.' : 'Batch gần nhất đã quá hạn cập nhật.')
      : topbarBatchLabel
  const { tickets, errorMessage, dataSource, loading, ticketLoadFailed, notice, setNotice } = useTickets()
  const navigate = useNavigate()
  const location = useLocation()
  const userName = displayName || t('Người dùng')
  const nameParts = userName.trim().split(/\s+/)
  const avatar = (nameParts.length > 1 ? [nameParts[0], nameParts[nameParts.length - 1]] : nameParts)
    .map(part => Array.from(part ?? '')[0]).join('').toLocaleUpperCase('vi')
  const currentPage = navigation.find(item => item.to === location.pathname)
  const isTicketDetail = location.pathname.startsWith('/tickets/')
  const workspaceLocation = isTicketDetail
    ? 'Chi tiết ticket'
    : currentPage?.label ?? 'Không gian làm việc'
  useEffect(() => {
    document.title = `${t(workspaceLocation)} | Support AI`
  }, [workspaceLocation, t])
  const PageIcon = isTicketDetail ? TicketIcon : currentPage?.icon ?? House
  const sourceLabel = loading ? 'Đang tải' : ticketLoadFailed ? 'Không tải được dữ liệu' : dataSource === 'api' ? 'Backend API' : 'Dữ liệu minh họa'
  const [search, setSearch] = useState('')
  const [menuOpen, setMenuOpen] = useState(false)
  const [showHelp, setShowHelp] = useState(false)
  const sidebarRef = useRef<HTMLElement>(null)
  const menuButtonRef = useRef<HTMLButtonElement>(null)
  const searchWrap = useRef<HTMLDivElement>(null)
  const searchInput = useRef<HTMLInputElement>(null)
  const headingRef = useRef<HTMLDivElement>(null)
  const previousPath = useRef(location.pathname)
  const searchOpen = Boolean(search.trim())
  const results = searchOpen ? tickets.filter(ticket =>
    `${ticket.id} ${ticket.title} ${ticket.customerName}`.toLocaleLowerCase('vi')
      .includes(search.trim().toLocaleLowerCase('vi'))).slice(0, 6) : []

  useEffect(() => {
    if (!searchOpen) return
    function dismissOutside(event: PointerEvent) {
      if (event.target instanceof Node && !searchWrap.current?.contains(event.target)) setSearch('')
    }
    // Enter leaves the results open with focus on the document.
    function dismissAfterEnter(event: KeyboardEvent) {
      if (event.key === 'Escape' && event.target === document.body) closeSearch()
    }
    document.addEventListener('pointerdown', dismissOutside)
    document.addEventListener('keydown', dismissAfterEnter)
    return () => {
      document.removeEventListener('pointerdown', dismissOutside)
      document.removeEventListener('keydown', dismissAfterEnter)
    }
  }, [searchOpen])

  function closeSearch() {
    setSearch('')
    searchInput.current?.focus({ preventScroll: true })
  }

  useLayoutEffect(() => {
    const content = headingRef.current
    if (content) return animateEntrance(content.querySelectorAll(routeMotionGroups), content)
  }, [location.pathname])

  useEffect(() => {
    setMenuOpen(false)
    setSearch('')

    if (previousPath.current !== location.pathname) {
      headingRef.current?.focus({ preventScroll: true })
      window.scrollTo({ top: 0 })
      previousPath.current = location.pathname
    }
  }, [location.pathname])

  useEffect(() => {
    if (!menuOpen) return
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    sidebarRef.current?.querySelector<HTMLButtonElement>('.sidebar-close')?.focus()
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') setMenuOpen(false)
      if (event.key === 'Tab') {
        const items = sidebarRef.current?.querySelectorAll<HTMLElement>('a, button:not([hidden] button)')
        if (!items?.length) return
        const first = items[0], last = items[items.length - 1]
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
      }
    }
    window.addEventListener('keydown', onKey)
    const desktop = window.matchMedia('(min-width: 961px)')
    const closeOnDesktop = () => { if (desktop.matches) setMenuOpen(false) }
    desktop.addEventListener('change', closeOnDesktop)
    return () => {
      document.body.style.overflow = previousOverflow
      window.removeEventListener('keydown', onKey)
      desktop.removeEventListener('change', closeOnDesktop)
      menuButtonRef.current?.focus()
    }
  }, [menuOpen])


  useEffect(() => {
    const state = location.state as {
      roleDenied?: boolean
    } | null

    if (state?.roleDenied) {
      setNotice('Không có quyền truy cập trang này.')

      navigate(
        location.pathname + location.search + location.hash,
        {
          replace: true,
          state: null,
        }
      )
    }
  }, [
    location.pathname,
    location.search,
    location.hash,
    location.state,
    navigate,
    setNotice,
  ])

  return <div className={`app-shell crm-shell ${menuOpen ? 'menu-open' : ''}`} onKeyDown={finishSearch}>
    <a className="skip-link" href="#main-content">{t("Bỏ qua điều hướng")}</a>
    <header className="topbar">
      <button ref={menuButtonRef} className="mobile-menu-button" onClick={() => setMenuOpen(true)} aria-label={t("Mở menu điều hướng")} aria-controls="main-sidebar" aria-expanded={menuOpen}><Menu size={21} aria-hidden="true" /></button>
      <div className="workspace-location"><PageIcon size={22} aria-hidden="true" /><strong>{t(workspaceLocation)}</strong></div>
      <div ref={searchWrap} className="top-search-wrap" onKeyDown={event => { if (event.key === 'Escape' && search) closeSearch() }}>
        <div className="top-search"><Search size={17} aria-hidden="true" /><input ref={searchInput} value={search} onChange={event => setSearch(event.target.value)} placeholder={t("Tìm mã ticket, tiêu đề, khách hàng…")} aria-label={t("Tìm kiếm ticket toàn hệ thống")} />{search && <button className="search-clear" onClick={closeSearch} aria-label={t("Xóa tìm kiếm")}><X size={16} /></button>}</div>
        <MotionPresence open={searchOpen} className="global-search-results">
          <div className="dropdown-eyebrow">{t("Kết quả tìm kiếm ticket")}</div>
          {results.length ? results.map(ticket => <button key={ticket.id} className="global-search-result" onClick={() => { navigate(`/tickets?search=${encodeURIComponent(ticket.id)}`); setSearch('') }}>
            <TicketIcon size={18} aria-hidden="true" /><span className="result-copy"><strong>{ticket.title}</strong><small>{ticket.id} · {ticket.customerName}</small></span>
          </button>) : <p className="search-empty">{loading ? t('Đang tải danh sách ticket…') : ticketLoadFailed ? t('Chưa tải được danh sách ticket.') : t('Không tìm thấy ticket phù hợp.')}</p>}
        </MotionPresence>
      </div>
      <div className="top-actions">
        <button className="header-link" type="button" title={t("Trợ giúp")} aria-label={t("Trợ giúp")} onClick={() => setShowHelp(true)}><CircleHelp size={18} aria-hidden="true" /></button>
        <span className="batch-status" data-status={batchStatus} role="status" tabIndex={0}
          aria-describedby="batch-tooltip">
          <Layers3 size={16} aria-hidden="true" /><span>{topbarBatchLabel}</span>
          <span id="batch-tooltip" role="tooltip">{batchTooltip}</span>
        </span>
      </div>
    </header>
    {menuOpen && <div className="sidebar-backdrop" onClick={() => setMenuOpen(false)} aria-hidden="true" />}
    <aside ref={sidebarRef} id="main-sidebar" className="sidebar" aria-label="Workspace" role={menuOpen ? 'dialog' : undefined} aria-modal={menuOpen ? true : undefined}>
      <div className="sidebar-heading">
        <Link className="workspace-brand" to="/dashboard">
          <img className="workspace-logo" src={songNhatLogo} alt="" width={52} height={52} />
          <span className="workspace-wordmark">SONG NHẬT<small>Support Resolution Copilot</small></span>
        </Link>
        <button className="sidebar-close" onClick={() => setMenuOpen(false)} aria-label={t("Đóng menu")}><X size={20} aria-hidden="true" /></button>
      </div>
      <nav className="navigation" aria-label={t("Điều hướng chính")}>
        {navigation.filter(item => role !== null && item.roles.includes(role))
          .map(({ to, label, accessibleLabel, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              aria-label={t(accessibleLabel)}
              className={({ isActive }) =>
                `nav-item ${isActive ? 'active' : ''}`
              }
              onClick={() => setMenuOpen(false)}
            >
              <Icon size={21} aria-hidden="true" />
              {t(label)}
            </NavLink>
            ))}
      </nav>

      <AccountMenu key={location.pathname + String(menuOpen)}>
        <div className="sidebar-staff"><span className="staff-avatar" aria-hidden="true">{avatar}</span><div><strong>{userName}</strong><small>{role ? t(roleLabels[role]) : t('Chưa xác định vai trò')}</small></div></div>
        <button className="logout-button" type="button" onClick={signOut} aria-label={t("Đăng xuất")}><LogOut size={17} aria-hidden="true" /><span>{t("Đăng xuất")}</span></button>
      </AccountMenu>
    </aside>
    <MotionPresence open={Boolean(notice)} className="toast-notice" role="status">
      {t(notice)}<button onClick={() => setNotice('')} aria-label={t("Đóng thông báo")}><X size={16} aria-hidden="true" /></button>
    </MotionPresence>
    <WorkspaceDialog open={showHelp} labelledBy="help-title" onClose={() => setShowHelp(false)}>
        <div className="enterprise-dialog-heading">
          <span className="enterprise-icon"><CircleHelp size={21} aria-hidden="true" /></span>
          <h2 id="help-title">{t("Trung tâm trợ giúp")}</h2>
          <button className="enterprise-icon-button" type="button" aria-label={t("Đóng trợ giúp")} onClick={() => setShowHelp(false)}><X size={18} aria-hidden="true" /></button>
        </div>
        <div className="enterprise-dialog-content">
          <p className="subtitle">{t("Chọn Tổng quan để theo dõi hoạt động. Danh sách ticket cho phép tìm kiếm, lọc và mở chi tiết yêu cầu. Báo cáo và thống kê hiển thị các chỉ số hỗ trợ.")}</p>
        </div>
        <div className="form-actions enterprise-dialog-actions">
          <button className="primary-button" type="button" data-initial-focus onClick={() => setShowHelp(false)}>{t("Đóng")}</button>
        </div>
    </WorkspaceDialog>
    <main id="main-content" className="main-content" tabIndex={-1}>
      <div className="page-content">
        <div ref={headingRef} tabIndex={-1} className="route-content"><Outlet /></div>
        <footer className="page-footer"><span>© 2026 SongNhat Support Resolution AI</span><span className="enterprise-inline" title={errorMessage ? t(errorMessage) : undefined}><Database size={14} aria-hidden="true" /> {t(sourceLabel)}</span></footer>
      </div>
    </main>
  </div>
}
