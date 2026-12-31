import { useSettings, useTranslate } from '../preferences/settings'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import {
  createUser, getUsers, getRevokedUsers, restoreUserAccess, revokeUserAccess, updateUserRole,
  type ServerUserRole,
} from '../services/userManagementService'
import { useAuth } from '../auth/AuthProvider'
import { useDashboardSummary } from '../context/DashboardSummaryProvider'
import { isCopilotDemo } from '../services/copilotService'
import {
  Users,
  UserCheck,
  UserX,
  Search,
  Pencil,
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Info,
  Plus,
  RotateCcw,
  ShieldCheck,
  X,
} from 'lucide-react'
import WorkspaceState from '../components/WorkspaceState'
import WorkspaceDialog from '../components/WorkspaceDialog'
import WorkspacePageHeader from '../components/WorkspacePageHeader'
import { readClaims, type UserRole } from '../auth/token'

interface ManagedUser {
  id: string
  fullName: string
  email: string
  role: UserRole
  isActive: boolean
  isProtected?: boolean
}

const roleLabels: Record<UserRole, string> = {
  STAFF: 'Nhân viên hỗ trợ',
  ENGINEER: 'Kỹ sư',
  MANAGER: 'Người quản trị tri thức',
  ADMIN: 'Quản trị viên',
}

const accountRoles: Record<ServerUserRole, UserRole> = {
  support_agent: 'STAFF',
  technical_approver: 'ENGINEER',
  knowledge_steward: 'MANAGER',
  administrator: 'ADMIN',
}

const demoUsers: ManagedUser[] = [
  {
    id: '1',
    fullName: 'Administrator',
    email: 'admin@example.com',
    role: 'ADMIN',
    isActive: true,
  },
  {
    id: '2',
    fullName: 'Staff Test',
    email: 'staff@example.com',
    role: 'STAFF',
    isActive: true,
  },
  {
    id: '3',
    fullName: 'Engineer Test',
    email: 'engineer@example.com',
    role: 'ENGINEER',
    isActive: true,
  },
  {
    id: '4',
    fullName: 'Manager Test',
    email: 'manager@example.com',
    role: 'MANAGER',
    isActive: false,
  },
]

function UserIdentity({ user }: { user: ManagedUser }) {
  const initials = user.fullName.trim().split(/\s+/).slice(0, 2).map(name => name[0]).join('').toLocaleUpperCase('vi')
  return (
    <div className="user-account">
      <span className={`user-avatar ${user.role.toLowerCase()}`} aria-hidden="true">{initials}</span>
      <div><strong>{user.fullName}</strong><small>{user.email}</small></div>
    </div>
  )
}

function AccountStatus({ active }: { active: boolean }) {
  const t = useTranslate()
  return <span className={`user-status-badge ${active ? 'active' : 'inactive'}`}>{active ? t('Đang hoạt động') : t('Đã vô hiệu hóa')}</span>
}

type AccountList = { users: ManagedUser[] } | { error: string }
const USERS_PER_PAGE = 10

function normalizeEmail(email: string) {
  return email.trim().toLowerCase()
}

function UserManagementWorkspace({ demo, token }: { demo: boolean; token: string | null }) {
  const t = useTranslate()
  const { refresh: refreshDashboardSummary } = useDashboardSummary()
  const english = useSettings().language === 'en'
  const [page, setPage] = useState(1)
  const currentEmail = normalizeEmail(readClaims(token)?.sub ?? '')
  const { role: currentRole } = useAuth()
  const canManage = currentRole === 'ADMIN' && Boolean(token && currentEmail)
  const [search, setSearch] = useState('')
  const [roleFilter, setRoleFilter] = useState('ALL')
  const [statusFilter, setStatusFilter] = useState('ALL')
  const [list, setList] = useState<AccountList | null>(() => demo ? { users: demoUsers } : null)
  const [revision, setRevision] = useState(0)
  const [editingUser, setEditingUser] = useState<ManagedUser | null>(null)
  const [newRole, setNewRole] = useState<UserRole>('STAFF')
  const [confirmingRole, setConfirmingRole] = useState(false)
  const [statusUser, setStatusUser] = useState<ManagedUser | null>(null)
  const [createOpen, setCreateOpen] = useState(false)
  const createForm = useRef<HTMLFormElement>(null)
  const pageHeading = useRef<HTMLHeadingElement>(null)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')
  const [message, setMessage] = useState('')

  useEffect(() => {
    if (demo) return
    const controller = new AbortController()
    const { signal } = controller

    async function loadAccounts() {
      try {
        const [accounts, revocations] = await Promise.all([getUsers(token, signal), getRevokedUsers(token, signal)])
        if (signal.aborted) return
        const revokedEmails = new Set(revocations.map(record => normalizeEmail(record.target_id)))
        setList({
          users: accounts.map(account => ({
            id: account.id,
            fullName: account.full_name,
            email: account.email,
            role: account.role,
            isProtected: account.is_protected,
            isActive: !revokedEmails.has(normalizeEmail(account.email)),
          })),
        })
      } catch (cause) {
        if (signal.aborted) return
        controller.abort()
        setList({ error: cause instanceof Error ? cause.message : 'Không thể tải tài khoản.' })
      }
    }

    void loadAccounts()
    return () => controller.abort()
  }, [demo, token, revision])

  const users = list && 'users' in list ? list.users : null
  const totalUsers = users?.length ?? 0
  const activeUsers = users?.filter(user => user.isActive).length ?? 0
  const inactiveUsers = totalUsers - activeUsers
  const query = search.trim().toLowerCase()
  const filteredUsers = (users ?? []).filter(user =>
    (user.fullName.toLowerCase().includes(query) || user.email.toLowerCase().includes(query)) &&
    (roleFilter === 'ALL' || user.role === roleFilter) &&
    (statusFilter === 'ALL' || user.isActive === (statusFilter === 'ACTIVE')),
  )

  const pageCount = Math.max(1, Math.ceil(filteredUsers.length / USERS_PER_PAGE))
  const currentPage = Math.min(page, pageCount)
  const start = (currentPage - 1) * USERS_PER_PAGE
  const visibleUsers = filteredUsers.slice(start, start + USERS_PER_PAGE)
  const roleTooltip = t('Thay đổi vai trò')

  function isProtected(user: ManagedUser) {
    return demo ? user.id === '1' : user.isProtected !== false || normalizeEmail(user.email) === currentEmail
  }

  function openRoleModal(user: ManagedUser) {
    if (!canManage || busy || isProtected(user)) return
    setActionError('')
    setMessage('')
    setConfirmingRole(false)
    setEditingUser(user)
    setNewRole(user.role)
  }

  function saveRole() {
    if (!canManage || busy || !editingUser || !users || isProtected(editingUser) || newRole === editingUser.role) return
    if (demo) {
      setList({ users: users.map(user => user.id === editingUser.id ? { ...user, role: newRole } : user) })
      setEditingUser(null)
      return
    }
    if (!confirmingRole) {
      setConfirmingRole(true)
      return
    }
    void saveAccountChange(async () => {
      const saved = await updateUserRole(token, editingUser.id, newRole)
      refreshDashboardSummary()
      return `Đã đổi vai trò của ${saved.email}.`
    })
  }

  function resetFilters() {
    setPage(1)
    setSearch('')
    setRoleFilter('ALL')
    setStatusFilter('ALL')
  }

  function refreshAccounts() {
    setList(null)
    setRevision(current => current + 1)
  }

  async function saveAccountChange(operation: () => Promise<string>) {
    if (busy || !token || demo || !canManage) return
    setBusy(true)
    setActionError('')
    setMessage('')
    try {
      setMessage(await operation())
      setEditingUser(null)
      setCreateOpen(false)
      setStatusUser(null)
      refreshAccounts()
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : 'Không thể lưu thay đổi.')
    } finally {
      setBusy(false)
    }
  }

  function toggleUserStatus() {
    const user = statusUser
    if (!user || isProtected(user) || !users) return

    if (demo) {
      setList({ users: users.map(account => account.id === user.id ? { ...account, isActive: !user.isActive } : account) })
      setStatusUser(null)
      return
    }

    void saveAccountChange(async () => {
      if (user.isActive) {
        await revokeUserAccess(token, user.email, 'Vô hiệu hóa từ trang Quản lý người dùng')
        refreshDashboardSummary()
        return `Đã vô hiệu hóa tài khoản ${user.email}.`
      }
      const restored = await restoreUserAccess(token, user.email)
      if (restored) refreshDashboardSummary()
      return restored
        ? `Đã kích hoạt lại tài khoản ${user.email}.`
        : `Tài khoản ${user.email} đã ở trạng thái hoạt động.`
    })
  }

  function createAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const fullName = String(data.get('full_name')).trim()
    const password = String(data.get('password'))
    if (!fullName) {
      setActionError('Vui lòng nhập họ và tên.')
      return
    }
    if (new TextEncoder().encode(password).length > 72) {
      setActionError('Mật khẩu không được vượt quá 72 byte.')
      return
    }

    void saveAccountChange(async () => {
      const account = await createUser(token, {
        full_name: fullName,
        email: normalizeEmail(String(data.get('email'))),
        password,
        role: data.get('role') as ServerUserRole,
      })
      createForm.current?.reset()
      return `Đã tạo tài khoản ${account.email}.`
    })
  }

  function closeAccountDialog() {
    if (busy) return
    createForm.current?.reset()
    setCreateOpen(false)
    setEditingUser(null)
    setStatusUser(null)
    setActionError('')
  }


  return (
    <div className="enterprise-page user-management-page workspace-page">
      <WorkspacePageHeader title={t("Quản lý người dùng")} description={t("Theo dõi tài khoản, vai trò và trạng thái truy cập.")} icon={Users} headingRef={pageHeading}
        action={!demo && (
          <button type="button" className="primary-button enterprise-button" onClick={() => setCreateOpen(true)} disabled={!token || busy}>
            <Plus size={17} aria-hidden="true" /> {t("Tạo tài khoản")}
          </button>
        )} />

      {demo && <p className="enterprise-notice" role="note">
        <Info size={18} aria-hidden="true" />
        {t('Dữ liệu minh họa. Thay đổi chỉ áp dụng trong phiên hiện tại.')}
      </p>}
      {message && <p className="enterprise-notice is-success motion-content-ready" role="status"><ShieldCheck size={18} aria-hidden="true" /> {t(message)}</p>}
      <div className="user-stats-grid">
        <section className="panel user-stat-card">
          <span className="user-stat-icon total"><Users size={21} aria-hidden="true" /></span>
          <div><p>{t("Tổng tài khoản")}</p><strong>{users ? totalUsers : '—'}</strong></div>
        </section>
        <section className="panel user-stat-card">
          <span className="user-stat-icon active"><UserCheck size={21} aria-hidden="true" /></span>
          <div><p>{t("Đang hoạt động")}</p><strong>{users ? activeUsers : '—'}</strong></div>
        </section>
        <section className="panel user-stat-card">
          <span className="user-stat-icon inactive"><UserX size={21} aria-hidden="true" /></span>
          <div><p>{t("Đã vô hiệu hóa")}</p><strong>{users ? inactiveUsers : '—'}</strong></div>
        </section>
      </div>

      <div className="workspace-rail-layout user-directory-layout">
        <section className="panel user-table-panel enterprise-table-card workspace-data-card" aria-labelledby="user-table-title">
          <div className="workspace-card-heading">
            <h2 id="user-table-title">{t("Danh sách tài khoản")}</h2>
            {users && <span className="enterprise-tag">{filteredUsers.length.toLocaleString('vi-VN')} {t("tài khoản")}</span>}
          </div>
          <div className="workspace-filter-grid user-filter-grid">
            <label className="field-label">{t("Tìm kiếm")}
              <span className="workspace-search">
                <Search size={17} aria-hidden="true" />
                <input type="search" placeholder={t("Tìm tên hoặc email…")} aria-label={t("Tìm kiếm người dùng")} value={search} onChange={event => { setSearch(event.target.value); setPage(1) }} />
              </span>
            </label>
            <label className="field-label">{t("Vai trò")}
              <select aria-label={t("Lọc theo vai trò")} value={roleFilter} onChange={event => { setRoleFilter(event.target.value); setPage(1) }}>
                <option value="ALL">{t("Tất cả vai trò")}</option>
                {Object.entries(roleLabels).map(([role, label]) => <option key={role} value={role}>{t(label)}</option>)}
              </select>
            </label>
            <label className="field-label">{t("Trạng thái")}
              <select aria-label={t("Lọc theo trạng thái")} value={statusFilter} onChange={event => { setStatusFilter(event.target.value); setPage(1) }}>
                <option value="ALL">{t("Tất cả trạng thái")}</option>
                <option value="ACTIVE">{t("Đang hoạt động")}</option>
                <option value="INACTIVE">{t("Đã vô hiệu hóa")}</option>
              </select>
            </label>
            <button type="button" className="secondary-button" onClick={resetFilters} disabled={!search && roleFilter === 'ALL' && statusFilter === 'ALL'}><RotateCcw size={16} aria-hidden="true" /> {t("Xóa bộ lọc")}</button>
          </div>
          {list === null && <WorkspaceState status="loading" title={t("Đang tải tài khoản…")} />}
          {list && 'error' in list && (
            <WorkspaceState status="error" title={t("Không tải được danh sách tài khoản")} description={t(list.error)}>
              <button type="button" className="secondary-button" onClick={refreshAccounts} disabled={busy}>{t("Thử lại")}</button>
            </WorkspaceState>
          )}
          {users && users.length === 0 && <WorkspaceState title={t("Chưa có tài khoản")} description={t("Tạo tài khoản để bắt đầu quản lý quyền truy cập.")} />}
          {users && users.length > 0 && filteredUsers.length === 0 && (
            <WorkspaceState title={t("Không tìm thấy tài khoản phù hợp")} description={t("Thử đổi từ khóa hoặc xóa bộ lọc.")}>
              <button type="button" className="secondary-button" onClick={resetFilters}>{t("Hiện tất cả tài khoản")}</button>
            </WorkspaceState>
          )}
          {filteredUsers.length > 0 && <>
            <p className="enterprise-table-hint">{t("Cuộn ngang để xem trạng thái và thao tác.")}</p>
            <div className="user-table-wrapper motion-content-ready" role="region" aria-label={t("Bảng tài khoản")} tabIndex={0}>
              <table className="user-management-table">
                <thead><tr>
                  <th scope="col">{t("Người dùng")}</th><th scope="col">{t("Vai trò")}</th><th scope="col">{t("Trạng thái")}</th><th scope="col">{t("Thao tác")}</th>
                </tr></thead>
                <tbody>
                  {visibleUsers.map(user => {
                    const statusAction = user.isActive ? t('Vô hiệu hóa tài khoản') : t('Kích hoạt tài khoản')
                    const statusTooltip = busy ? t('Đang xử lý…') : statusAction
                    return (
                      <tr key={user.id}>
                        <td><UserIdentity user={user} /></td>
                        <td><span className={`user-role-badge ${user.role.toLowerCase()}`}>{t(roleLabels[user.role])}</span></td>
                        <td><AccountStatus active={user.isActive} /></td>
                        <td>
                          {isProtected(user) ? (
                            <span className="user-protected-label enterprise-inline"><ShieldCheck size={16} aria-hidden="true" /> {t("Được bảo vệ")}</span>
                          ) : (
                            <div className="user-row-actions">
                              <span title={roleTooltip}>
                                <button type="button" disabled={busy || !canManage} className="user-action-button edit" title={roleTooltip}
                                  aria-label={t(`Thay đổi vai trò của ${user.fullName}`)} onClick={() => openRoleModal(user)}>
                                  <Pencil size={17} aria-hidden="true" />
                                </button>
                              </span>
                              <span title={statusTooltip}>
                                <button type="button" className={`user-action-button ${user.isActive ? 'disable' : 'enable'}`} title={statusTooltip}
                                  aria-label={`${statusAction} ${user.fullName}`} onClick={() => setStatusUser(user)} disabled={busy}>
                                  {user.isActive ? <UserX size={17} aria-hidden="true" /> : <UserCheck size={17} aria-hidden="true" />}
                                </button>
                              </span>
                            </div>
                          )}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </>}
          {users && <div className="user-table-footer">
            <span role="status">{t("Hiển thị")} {pageCount > 1
              ? `${start + 1}–${start + visibleUsers.length} ${t("trên")} ${filteredUsers.length}`
              : `${filteredUsers.length}/${totalUsers}`} {t("tài khoản")}</span>
            {pageCount > 1 && <nav className="pagination" aria-label={english ? 'Account pagination' : 'Phân trang tài khoản'}>
              <button type="button" aria-label={t("Trang trước")} disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}>
                <ChevronLeft size={17} aria-hidden="true" />
              </button>
              <span aria-current="page">{t("Trang")} {currentPage} / {pageCount}</span>
              <button type="button" aria-label={t("Trang sau")} disabled={currentPage === pageCount} onClick={() => setPage(currentPage + 1)}>
                <ChevronRight size={17} aria-hidden="true" />
              </button>
            </nav>}
          </div>}
        </section>
        <aside className="panel user-role-summary" aria-labelledby="user-role-summary-title">
          <h2 id="user-role-summary-title" className="enterprise-icon-title"><ShieldCheck size={19} aria-hidden="true" /> {t("Vai trò trong hệ thống")}</h2>
          {users ? <dl>
            {Object.entries(roleLabels).map(([role, label]) => <div key={role}>
              <dt><span className={`user-role-badge ${role.toLowerCase()}`}>{t(label)}</span></dt>
              <dd>{users.filter(user => user.role === role).length.toLocaleString('vi-VN')}</dd>
            </div>)}
          </dl> : <p className="subtitle">{list === null ? t('Đang tải dữ liệu vai trò…') : t('Chưa có dữ liệu vai trò')}</p>}
        </aside>
      </div>

      <WorkspaceDialog open={createOpen} labelledBy="user-create-modal-title" className="user-dialog user-directory-dialog" onClose={closeAccountDialog}>
        {createOpen && (
          <form ref={createForm} onSubmit={createAccount} aria-busy={busy}>
            <div className="enterprise-dialog-heading">
              <span className="enterprise-icon"><Plus size={21} aria-hidden="true" /></span>
              <h2 id="user-create-modal-title">{t("Tạo tài khoản")}</h2>
              <button type="button" className="enterprise-icon-button" aria-label={t("Đóng")} onClick={closeAccountDialog} disabled={busy}><X size={19} aria-hidden="true" /></button>
            </div>
            <div className="enterprise-dialog-content user-create-fields">
              <label className="field-label">{t("Họ và tên")}
                <input data-initial-focus name="full_name" maxLength={100} autoComplete="off" required disabled={busy} />
              </label>
              <label className="field-label">Email
                <input name="email" type="email" autoComplete="off" required disabled={busy} />
              </label>
              <label className="field-label">{t("Mật khẩu")}
                <input name="password" type="password" minLength={8} maxLength={72} autoComplete="new-password" required disabled={busy} />
              </label>
              <label className="field-label">{t("Vai trò")}
                <select name="role" disabled={busy}>
                  {Object.entries(accountRoles).map(([role, label]) => <option key={role} value={role}>{t(roleLabels[label])}</option>)}
                </select>
              </label>
              {actionError && <p className="enterprise-notice is-error" role="alert">{t(actionError)}</p>}
            </div>
            <div className="form-actions enterprise-dialog-actions">
              <button type="button" className="secondary-button" onClick={closeAccountDialog} disabled={busy}>{t("Hủy")}</button>
              <button type="submit" className="primary-button" disabled={busy}>{busy ? t('Đang tạo…') : t('Tạo tài khoản')}</button>
            </div>
          </form>
        )}
      </WorkspaceDialog>

      <WorkspaceDialog open={editingUser !== null} labelledBy="user-role-modal-title" className="user-dialog user-directory-dialog" onClose={closeAccountDialog} fallbackFocus={pageHeading}>
        {editingUser && <>
          <div className="enterprise-dialog-heading">
            <span className="enterprise-icon"><ShieldCheck size={21} aria-hidden="true" /></span>
            <h2 id="user-role-modal-title">{confirmingRole ? t('Xác nhận đổi vai trò?') : t('Thay đổi vai trò')}</h2>
            <button type="button" className="enterprise-icon-button" aria-label={t("Đóng")} onClick={closeAccountDialog} disabled={busy}><X size={19} aria-hidden="true" /></button>
          </div>
          <div className="enterprise-dialog-content">
            <div className="user-dialog-identity">
              <UserIdentity user={editingUser} />
              <span className={`user-role-badge ${editingUser.role.toLowerCase()}`}>{t(roleLabels[editingUser.role])}</span>
            </div>
            <label className="field-label">{t("Vai trò mới")}
              <select data-initial-focus value={newRole} disabled={busy || confirmingRole} onChange={event => setNewRole(event.target.value as UserRole)}>
                {Object.entries(roleLabels).map(([role, label]) => <option key={role} value={role}>{t(label)} ({role})</option>)}
              </select>
            </label>
            {demo && <p className="enterprise-notice"><Info size={16} aria-hidden="true" /> {t("Thay đổi chỉ áp dụng trên dữ liệu minh họa.")}</p>}
            {confirmingRole && <p className="enterprise-notice" role="status">
              <Info size={16} aria-hidden="true" /> {t('Xác nhận thay đổi quyền truy cập của tài khoản này.')}
            </p>}
            {actionError && <p className="enterprise-notice is-error" role="alert">{t(actionError)}</p>}
          </div>
          <div className="form-actions enterprise-dialog-actions">
            <button type="button" className="secondary-button" onClick={closeAccountDialog} disabled={busy}>{t("Hủy")}</button>
            <button type="button" className="primary-button" onClick={saveRole} disabled={busy || !canManage || newRole === editingUser.role}>
              {busy ? t('Đang xử lý…') : demo ? t('Áp dụng minh họa') : confirmingRole ? t('Xác nhận') : t('Lưu thay đổi')}
            </button>
          </div>
        </>}
      </WorkspaceDialog>

      <WorkspaceDialog open={statusUser !== null} labelledBy="user-status-modal-title" className="user-dialog user-directory-dialog" onClose={closeAccountDialog} fallbackFocus={pageHeading}>
        {statusUser && <>
          <div className="enterprise-dialog-heading">
            <span className={`enterprise-icon ${statusUser.isActive ? 'is-error' : 'is-success'}`}>
              {statusUser.isActive ? <UserX size={21} aria-hidden="true" /> : <UserCheck size={21} aria-hidden="true" />}
            </span>
            <h2 id="user-status-modal-title">{statusUser.isActive ? t('Vô hiệu hóa tài khoản?') : t('Kích hoạt lại tài khoản?')}</h2>
            <button type="button" className="enterprise-icon-button" aria-label={t("Đóng")} onClick={closeAccountDialog} disabled={busy}><X size={19} aria-hidden="true" /></button>
          </div>
          <div className="enterprise-dialog-content">
            <div className="user-dialog-identity"><UserIdentity user={statusUser} /></div>
            <div className="user-status-preview"><AccountStatus active={statusUser.isActive} /><ArrowRight size={17} aria-hidden="true" /><AccountStatus active={!statusUser.isActive} /></div>
            {demo && <p className="enterprise-notice"><Info size={16} aria-hidden="true" /> {t("Thao tác chỉ áp dụng trên dữ liệu minh họa.")}</p>}
            {actionError && <p className="enterprise-notice is-error" role="alert">{t(actionError)}</p>}
          </div>
          <div className="form-actions enterprise-dialog-actions">
            <button type="button" className="secondary-button" data-initial-focus onClick={closeAccountDialog} disabled={busy}>{t("Hủy")}</button>
            <button type="button" className={statusUser.isActive ? 'user-confirm-button danger' : 'primary-button'} onClick={toggleUserStatus} disabled={busy}>
              {busy ? t('Đang xử lý…') : statusUser.isActive ? t('Vô hiệu hóa') : t('Kích hoạt lại')}
            </button>
          </div>
        </>}
      </WorkspaceDialog>
    </div>
  )
}

export default function UserManagement() {
  const { token } = useAuth()
  return <UserManagementWorkspace key={token} token={token} demo={isCopilotDemo(token)} />
}
