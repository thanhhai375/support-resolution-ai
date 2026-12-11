import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { CircleHelp, Database, BookOpen, ChevronRight, LayoutDashboard, BarChart3, Sparkles, Users, LogOut, Menu, Search, Ticket as TicketIcon, X } from 'lucide-react'
import { useAuth } from '../auth/AuthProvider'
import { readClaims } from '../auth/token'
import { useTickets } from '../context/TicketsProvider'
import WorkspaceDialog from '../components/WorkspaceDialog'
import MotionPresence from '../components/MotionPresence'
import { animateEntrance } from '../components/motionEntrance'
import songNhatLogo from '../assets/songnhat/songnhat-logo.png'


const roleLabels = {
  STAFF: 'Nhân viên hỗ trợ',
  ENGINEER: 'Kỹ sư',
  MANAGER: 'Quản lý',
  ADMIN: 'Quản trị viên',
}
const navigation = [
  {
    to: '/dashboard',
    label: 'Tổng quan',
    accessibleLabel: 'Live Dashboard',
    icon: LayoutDashboard,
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
  to: '/knowledge-base',
  label: 'Thư viện tài liệu',
  accessibleLabel: 'Knowledge Base',
  icon: BookOpen,
  roles: ['STAFF', 'ENGINEER', 'MANAGER', 'ADMIN'],
},
  {
    to: '/analytics',
    label: 'Báo cáo & Thống kê',
    accessibleLabel: 'Analytics',
    icon: BarChart3,
    roles: ['MANAGER', 'ADMIN'],
  },
    {
    to: '/ai-settings',
    label: 'Cài đặt AI',
    accessibleLabel: 'AI Settings',
    icon: Sparkles,
    roles: ['MANAGER', 'ADMIN'],
  },
  {
    to: '/user-management',
    label: 'Quản lý người dùng',
    accessibleLabel: 'User Management',
    icon: Users,
    roles: ['ADMIN'],
  },
]

const navigationSections = [
  { label: 'Vận hành', items: navigation.slice(0, 3) },
  { label: 'Quản trị', items: navigation.slice(3) },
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

export default function MainLayout() {
  const { token, role, signOut } = useAuth()
  const { tickets, errorMessage, dataSource, loading, ticketLoadFailed, notice, setNotice } = useTickets()
  const navigate = useNavigate()
  const location = useLocation()
  const userName = readClaims(token)?.name || readClaims(token)?.sub || 'Người dùng'
  const avatar = Array.from(userName)[0].toLocaleUpperCase('vi')
  const workspaceLocation = location.pathname.startsWith('/tickets/')
    ? 'Chi tiết ticket'
    : navigation.find(item => item.to === location.pathname)?.label ?? 'Không gian làm việc'
  const sourceLabel = loading ? 'Đang tải' : ticketLoadFailed ? 'Không tải được dữ liệu' : dataSource === 'api' ? 'Backend API' : 'Dữ liệu minh họa'
  const [search, setSearch] = useState('')
  const [menuOpen, setMenuOpen] = useState(false)
  const [online, setOnline] = useState(navigator.onLine)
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
    const update = () => setOnline(navigator.onLine)
    window.addEventListener('online', update)
    window.addEventListener('offline', update)
    return () => { window.removeEventListener('online', update); window.removeEventListener('offline', update) }
  }, [])

  useEffect(() => {
    if (!searchOpen) return
    function dismissOutside(event: PointerEvent) {
      if (event.target instanceof Node && !searchWrap.current?.contains(event.target)) setSearch('')
    }
    document.addEventListener('pointerdown', dismissOutside)
    return () => document.removeEventListener('pointerdown', dismissOutside)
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
    document.title = `${navigation.find(item => item.to === location.pathname)?.label ?? 'Workspace'} | Support AI`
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
        const items = sidebarRef.current?.querySelectorAll<HTMLElement>('a, button')
        if (!items?.length) return
        const first = items[0], last = items[items.length - 1]
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
      }
    }
    window.addEventListener('keydown', onKey)
    const desktop = window.matchMedia('(min-width: 721px)')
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

  return <div className={`app-shell crm-shell ${menuOpen ? 'menu-open' : ''}`}>
    <a className="skip-link" href="#main-content">Bỏ qua điều hướng</a>
    <header className="topbar">
      <button ref={menuButtonRef} className="mobile-menu-button" onClick={() => setMenuOpen(true)} aria-label="Mở menu điều hướng" aria-controls="main-sidebar" aria-expanded={menuOpen}><Menu size={21} aria-hidden="true" /></button>
      <Link className="brand" to="/dashboard" aria-label="SongNhat · Tổng quan">
        <img className="workspace-logo" src={songNhatLogo} alt="" width={34} height={34} />
        SongNhat
      </Link>
      <div className="workspace-location"><span>Không gian làm việc</span><ChevronRight size={14} aria-hidden="true" /><strong>{workspaceLocation}</strong></div>
      <div ref={searchWrap} className="top-search-wrap" onKeyDown={event => { if (event.key === 'Escape' && search) closeSearch() }}>
        <div className="top-search"><Search size={17} aria-hidden="true" /><input ref={searchInput} value={search} onChange={event => setSearch(event.target.value)} placeholder="Tìm mã ticket, tiêu đề, khách hàng…" aria-label="Tìm kiếm ticket toàn hệ thống" />{search && <button className="search-clear" onClick={closeSearch} aria-label="Xóa tìm kiếm"><X size={16} /></button>}</div>
        <MotionPresence open={searchOpen} className="global-search-results">
          <div className="dropdown-eyebrow">Kết quả tìm kiếm ticket</div>
          {results.length ? results.map(ticket => <button key={ticket.id} className="global-search-result" onClick={() => { navigate(`/tickets?search=${encodeURIComponent(ticket.id)}`); setSearch('') }}>
            <TicketIcon size={18} aria-hidden="true" /><span className="result-copy"><strong>{ticket.title}</strong><small>{ticket.id} · {ticket.customerName}</small></span>
          </button>) : <p className="search-empty">{loading ? 'Đang tải danh sách ticket…' : ticketLoadFailed ? 'Chưa tải được danh sách ticket.' : 'Không tìm thấy ticket phù hợp.'}</p>}
        </MotionPresence>
      </div>
      <div className="top-actions">
        <button className="header-link" type="button" title="Trợ giúp" aria-label="Trợ giúp" onClick={() => setShowHelp(true)}><CircleHelp size={18} aria-hidden="true" /></button>
        <span className="system-status" role="status"><span className={`dot ${online ? 'green-dot' : 'red-dot'}`} /><span>{online ? 'Trực tuyến' : 'Ngoại tuyến'}</span></span>
        <button className="logout-button" type="button" onClick={signOut} title="Đăng xuất" aria-label="Logout"><LogOut size={17} aria-hidden="true" /><span>Đăng xuất</span></button>
      </div>
    </header>
    {menuOpen && <div className="sidebar-backdrop" onClick={() => setMenuOpen(false)} aria-hidden="true" />}
    <aside ref={sidebarRef} id="main-sidebar" className="sidebar" aria-label="Workspace" role={menuOpen ? 'dialog' : undefined} aria-modal={menuOpen ? true : undefined}>
      <div className="sidebar-heading">
        <Link className="workspace-brand" to="/dashboard">
          <img className="workspace-logo" src={songNhatLogo} alt="" width={50} height={44} />
          <span className="workspace-wordmark">SONG NHẬT<small>Support Resolution AI</small></span>
        </Link>
        <button className="sidebar-close" onClick={() => setMenuOpen(false)} aria-label="Đóng menu"><X size={20} aria-hidden="true" /></button>
      </div>
      <nav className="navigation" aria-label="Điều hướng chính">
        {navigationSections.map(({ label, items }) => {
          const visibleItems = items.filter(item => role !== null && item.roles.includes(role))
          if (!visibleItems.length) return null
          return <div className="nav-section" key={label}>
            <p className="nav-caption">{label}</p>
            {visibleItems.map(({ to, label: itemLabel, accessibleLabel, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              aria-label={accessibleLabel}
              className={({ isActive }) =>
                `nav-item ${isActive ? 'active' : ''}`
              }
              onClick={() => setMenuOpen(false)}
            >
              <Icon size={16} aria-hidden="true" />
              {itemLabel}
            </NavLink>
            ))}
          </div>
        })}
      </nav>

      <div className="sidebar-staff"><span className="staff-avatar" aria-hidden="true">{avatar}</span><div><strong>{userName}</strong><small>{role ? roleLabels[role] : 'Chưa xác định vai trò'}</small></div></div>
    </aside>
    <MotionPresence open={Boolean(notice)} className="toast-notice" role="status">
      {notice}<button onClick={() => setNotice('')} aria-label="Đóng thông báo"><X size={16} aria-hidden="true" /></button>
    </MotionPresence>
    <WorkspaceDialog open={showHelp} labelledBy="help-title" onClose={() => setShowHelp(false)}>
        <div className="enterprise-dialog-heading">
          <span className="enterprise-icon"><CircleHelp size={21} aria-hidden="true" /></span>
          <h2 id="help-title">Trung tâm trợ giúp</h2>
          <button className="enterprise-icon-button" type="button" aria-label="Đóng trợ giúp" onClick={() => setShowHelp(false)}><X size={18} aria-hidden="true" /></button>
        </div>
        <div className="enterprise-dialog-content">
          <p className="subtitle">Chọn Tổng quan để theo dõi hoạt động. Danh sách ticket cho phép tìm kiếm, lọc và mở chi tiết yêu cầu. Báo cáo và thống kê hiển thị các chỉ số hỗ trợ.</p>
        </div>
        <div className="form-actions enterprise-dialog-actions">
          <button className="primary-button" type="button" data-initial-focus onClick={() => setShowHelp(false)}>Đóng</button>
        </div>
    </WorkspaceDialog>
    <main id="main-content" className="main-content" tabIndex={-1}>
      <div className="page-content">
        <div ref={headingRef} tabIndex={-1} className="route-content"><Outlet /></div>
        <footer className="page-footer"><span>© 2026 SongNhat Support Resolution AI</span><span className="enterprise-inline" title={errorMessage || undefined}><Database size={14} aria-hidden="true" /> {sourceLabel}</span></footer>
      </div>
    </main>
  </div>
}
