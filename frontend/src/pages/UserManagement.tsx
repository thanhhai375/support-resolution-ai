import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { useAuth } from '../auth/AuthProvider'
import { isCopilotDemo } from '../services/copilotService'
import {
  Users,
  UserCheck,
  UserX,
  Search,
  Pencil,
  ArrowRight,
  Info,
  RotateCcw,
  ShieldCheck,
  X,
} from 'lucide-react'
import WorkspaceState from '../components/WorkspaceState'
import WorkspaceDialog from '../components/WorkspaceDialog'
import type { UserRole } from '../auth/token'

interface ManagedUser {
  id: string
  fullName: string
  email: string
  role: UserRole
  isActive: boolean
}

const roleLabels: Record<UserRole, string> = {
  STAFF: 'Nhân viên hỗ trợ',
  ENGINEER: 'Kỹ sư',
  MANAGER: 'Quản lý',
  ADMIN: 'Quản trị viên',
}

// CRM-64: Dữ liệu minh họa giao diện.
// Chưa kết nối API danh sách tài khoản.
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
  return <span className={`user-status-badge ${active ? 'active' : 'inactive'}`}>{active ? 'Đang hoạt động' : 'Đã vô hiệu hóa'}</span>
}

function DemoUserManagement() {
  const [search, setSearch] = useState('')
  const [roleFilter, setRoleFilter] = useState('ALL')
  const [statusFilter, setStatusFilter] = useState('ALL')
  const [users, setUsers] = useState<ManagedUser[]>(demoUsers)

  const [editingUser, setEditingUser] =
  useState<ManagedUser | null>(null)

  const [newRole, setNewRole] =
  useState<UserRole>('STAFF')
  const [statusUser, setStatusUser] =
  useState<ManagedUser | null>(null)

  const totalUsers = users.length
  const activeUsers = users.filter(
  user => user.isActive
  ).length

  const inactiveUsers = totalUsers - activeUsers

  const filteredUsers = useMemo(() => {
    const query = search.trim().toLowerCase()

    return users.filter(user => {
      const matchesSearch =
        user.fullName.toLowerCase().includes(query) ||
        user.email.toLowerCase().includes(query)

      const matchesRole =
        roleFilter === 'ALL' ||
        user.role === roleFilter

      const matchesStatus =
        statusFilter === 'ALL' ||
        (statusFilter === 'ACTIVE' && user.isActive) ||
        (statusFilter === 'INACTIVE' && !user.isActive)

      return (
        matchesSearch &&
        matchesRole &&
        matchesStatus
      )
    })
  }, [users, search, roleFilter, statusFilter])


function openRoleModal(user: ManagedUser) {
  if (user.id === '1') return

  setEditingUser(user)
  setNewRole(user.role)
}

function saveRole() {
  if (!editingUser || editingUser.id === '1') return

  setUsers(current =>
    current.map(user =>
      user.id === editingUser.id
        ? { ...user, role: newRole }
        : user
    )
  )

  setEditingUser(null)
}

  function resetFilters() {
    setSearch('')
    setRoleFilter('ALL')
    setStatusFilter('ALL')
  }
  function toggleUserStatus() {
  if (!statusUser || statusUser.id === '1') return

  setUsers(current =>
    current.map(user =>
      user.id === statusUser.id
        ? { ...user, isActive: !user.isActive }
        : user
    )
  )

  setStatusUser(null)
}

  return (
    <div className="enterprise-page user-management-page">
      <header className="page-title-row">
        <div>
          <h1>Quản lý người dùng</h1>
          <p className="subtitle">Theo dõi tài khoản, vai trò và trạng thái truy cập.</p>
        </div>
      </header>

      <p className="enterprise-notice" role="note"><Info size={18} aria-hidden="true" /> Dữ liệu minh họa. Thay đổi trên màn hình chỉ áp dụng trong phiên hiện tại.</p>

      <div className="user-stats-grid">
        <section className="panel user-stat-card">
          <span className="user-stat-icon total"><Users size={21} aria-hidden="true" /></span>
          <div><p>Tổng tài khoản</p><strong>{totalUsers}</strong></div>
        </section>
        <section className="panel user-stat-card">
          <span className="user-stat-icon active"><UserCheck size={21} aria-hidden="true" /></span>
          <div><p>Đang hoạt động</p><strong>{activeUsers}</strong></div>
        </section>
        <section className="panel user-stat-card">
          <span className="user-stat-icon inactive"><UserX size={21} aria-hidden="true" /></span>
          <div><p>Đã vô hiệu hóa</p><strong>{inactiveUsers}</strong></div>
        </section>
      </div>

      <section className="panel user-table-panel enterprise-table-card" aria-labelledby="user-table-title">
        <div className="enterprise-section-heading enterprise-table-heading">
          <h2 id="user-table-title">Danh sách tài khoản</h2>
        </div>
        <div className="user-table-toolbar">
          <label className="user-search-box">
            <Search size={17} aria-hidden="true" />
            <input type="search" placeholder="Tìm tên hoặc email…" aria-label="Tìm kiếm người dùng" value={search} onChange={event => setSearch(event.target.value)} />
          </label>
          <select aria-label="Lọc theo vai trò" value={roleFilter} onChange={event => setRoleFilter(event.target.value)}>
            <option value="ALL">Tất cả vai trò</option>
            {Object.entries(roleLabels).map(([role, label]) => <option key={role} value={role}>{label}</option>)}
          </select>
          <select aria-label="Lọc theo trạng thái" value={statusFilter} onChange={event => setStatusFilter(event.target.value)}>
            <option value="ALL">Tất cả trạng thái</option>
            <option value="ACTIVE">Đang hoạt động</option>
            <option value="INACTIVE">Đã vô hiệu hóa</option>
          </select>
          <button type="button" className="secondary-button" onClick={resetFilters}><RotateCcw size={16} aria-hidden="true" /> Xóa bộ lọc</button>
        </div>
        {filteredUsers.length === 0 ? (
          <WorkspaceState title="Không tìm thấy tài khoản phù hợp" description="Thử đổi từ khóa hoặc xóa bộ lọc.">
            <button className="secondary-button" onClick={resetFilters}>Hiện tất cả tài khoản</button>
          </WorkspaceState>
        ) : <>
          <p className="enterprise-table-hint">Cuộn ngang để xem trạng thái và thao tác.</p>
          <div className="user-table-wrapper" role="region" aria-label="Bảng tài khoản" tabIndex={0}>
            <table className="user-management-table">
              <thead><tr>
                <th scope="col">Người dùng</th><th scope="col">Vai trò</th><th scope="col">Trạng thái</th><th scope="col">Thao tác</th>
              </tr></thead>
              <tbody>
                {filteredUsers.map(user => {
                  const statusAction = user.isActive ? 'Vô hiệu hóa tài khoản' : 'Kích hoạt tài khoản'
                  return (
                    <tr key={user.id}>
                      <td><UserIdentity user={user} /></td>
                      <td><span className={`user-role-badge ${user.role.toLowerCase()}`}>{roleLabels[user.role]}</span></td>
                      <td><AccountStatus active={user.isActive} /></td>
                      <td>
                        {user.id === '1' ? (
                          <span className="user-protected-label enterprise-inline"><ShieldCheck size={16} aria-hidden="true" /> Được bảo vệ</span>
                        ) : (
                          <div className="user-row-actions">
                            <button type="button" className="user-action-button edit" title="Thay đổi vai trò" aria-label={`Thay đổi vai trò của ${user.fullName}`} onClick={() => openRoleModal(user)}><Pencil size={16} aria-hidden="true" /></button>
                            <button type="button" className={`user-action-button ${user.isActive ? 'disable' : 'enable'}`} title={statusAction} aria-label={`${statusAction} ${user.fullName}`} onClick={() => setStatusUser(user)}>
                              {user.isActive ? <UserX size={17} aria-hidden="true" /> : <UserCheck size={17} aria-hidden="true" />}
                            </button>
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
        <div className="user-table-footer" role="status">Hiển thị {filteredUsers.length}/{totalUsers} tài khoản</div>
      </section>

      <WorkspaceDialog open={editingUser !== null} labelledBy="user-role-modal-title" className="user-dialog" onClose={() => setEditingUser(null)}>
        {editingUser && <>
          <div className="enterprise-dialog-heading">
            <span className="enterprise-icon"><ShieldCheck size={21} aria-hidden="true" /></span>
            <h2 id="user-role-modal-title">Thay đổi vai trò</h2>
            <button type="button" className="enterprise-icon-button" aria-label="Đóng" onClick={() => setEditingUser(null)}><X size={19} aria-hidden="true" /></button>
          </div>
          <div className="enterprise-dialog-content">
            <div className="user-dialog-identity">
              <UserIdentity user={editingUser} />
              <span className={`user-role-badge ${editingUser.role.toLowerCase()}`}>{roleLabels[editingUser.role]}</span>
            </div>
            <label className="field-label">Vai trò mới
              <select data-initial-focus value={newRole} onChange={event => setNewRole(event.target.value as UserRole)}>
                {Object.entries(roleLabels).map(([role, label]) => <option key={role} value={role}>{label} ({role})</option>)}
              </select>
            </label>
            <p className="enterprise-notice"><Info size={16} aria-hidden="true" /> Thay đổi chỉ áp dụng trên dữ liệu minh họa.</p>
          </div>
          <div className="form-actions enterprise-dialog-actions">
            <button type="button" className="secondary-button" onClick={() => setEditingUser(null)}>Hủy</button>
            <button type="button" className="primary-button" onClick={saveRole} disabled={newRole === editingUser.role}>Áp dụng minh họa</button>
          </div>
        </>}
      </WorkspaceDialog>

      <WorkspaceDialog open={statusUser !== null} labelledBy="user-status-modal-title" className="user-dialog" onClose={() => setStatusUser(null)}>
        {statusUser && <>
          <div className="enterprise-dialog-heading">
            <span className={`enterprise-icon ${statusUser.isActive ? 'is-error' : 'is-success'}`}>
              {statusUser.isActive ? <UserX size={21} aria-hidden="true" /> : <UserCheck size={21} aria-hidden="true" />}
            </span>
            <h2 id="user-status-modal-title">{statusUser.isActive ? 'Vô hiệu hóa tài khoản?' : 'Kích hoạt lại tài khoản?'}</h2>
            <button type="button" className="enterprise-icon-button" aria-label="Đóng" onClick={() => setStatusUser(null)}><X size={19} aria-hidden="true" /></button>
          </div>
          <div className="enterprise-dialog-content">
            <div className="user-dialog-identity"><UserIdentity user={statusUser} /></div>
            <div className="user-status-preview"><AccountStatus active={statusUser.isActive} /><ArrowRight size={17} aria-hidden="true" /><AccountStatus active={!statusUser.isActive} /></div>
            <p className="enterprise-notice"><Info size={16} aria-hidden="true" /> Thao tác chỉ áp dụng trên dữ liệu minh họa.</p>
          </div>
          <div className="form-actions enterprise-dialog-actions">
            <button type="button" className="secondary-button" data-initial-focus onClick={() => setStatusUser(null)}>Hủy</button>
            <button type="button" className={statusUser.isActive ? 'user-confirm-button danger' : 'primary-button'} onClick={toggleUserStatus}>{statusUser.isActive ? 'Vô hiệu hóa' : 'Kích hoạt lại'}</button>
          </div>
        </>}
      </WorkspaceDialog>
    </div>
  )
}

export default function UserManagement() {
  const { token } = useAuth()
  return isCopilotDemo(token) ? <DemoUserManagement /> : <ServerUserManagement />
}

const roles = {
  support_agent: 'STAFF',
  technical_approver: 'ENGINEER',
  knowledge_steward: 'MANAGER',
  administrator: 'ADMIN',
}
type Account = { id: string; email: string; full_name: string; role: keyof typeof roles }
const base = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

function ServerUserManagement() {
  const { token } = useAuth()
  const demo = isCopilotDemo(token)
  const [users, setUsers] = useState<Account[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  useEffect(() => {
    if (!token || demo) return
    const controller = new AbortController()
    fetch(`${base}/api/auth/users`, {
      headers: { Authorization: `Bearer ${token}` },
      signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]),
    }).then(async response => {
      if (!response.ok) throw new Error(`Không thể tải tài khoản (HTTP ${response.status}).`)
      const data: Account[] = await response.json()
      if (!controller.signal.aborted) setUsers(data)
    }).catch((cause: unknown) => {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Không thể tải tài khoản.')
    })
    return () => controller.abort()
  }, [token, demo])

  async function createAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || !token || demo) return
    const form = event.currentTarget
    const data = Object.fromEntries(new FormData(form))
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const response = await fetch(`${base}/api/auth/users`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
        signal: AbortSignal.timeout(15000),
      })
      if (response.status === 409) throw new Error('Email này đã được đăng ký.')
      if (!response.ok) throw new Error(`Không thể tạo tài khoản (HTTP ${response.status}).`)
      const account: Account = await response.json()
      setUsers(current => [...(current ?? []), account])
      form.reset()
      setMessage(`Đã tạo tài khoản ${account.email}.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Không thể tạo tài khoản.')
    } finally {
      setBusy(false)
    }
  }

  return <>
    <div className="page-title-row"><h1>Quản lý người dùng</h1></div>
    {demo ? <p>Đăng nhập bằng tài khoản quản trị để quản lý tài khoản trên máy chủ.</p> : <>
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
      <section className="panel settings-panel">
        <h2>Tài khoản</h2>
        {users ? <ul>{users.map(user => <li key={user.id}>{user.full_name} · {user.email} · {roles[user.role]}</li>)}</ul> :
          !error && <p role="status">Đang tải tài khoản…</p>}
      </section>
      <section className="panel settings-panel">
        <h2>Tạo tài khoản</h2>
        <form onSubmit={createAccount}>
          <fieldset disabled={busy}>
            <label className="field-label">Họ và tên<input name="full_name" maxLength={100} required /></label>
            <label className="field-label">Email<input name="email" type="email" autoComplete="off" required /></label>
            <label className="field-label">Mật khẩu<input name="password" type="password" minLength={8} maxLength={72} autoComplete="new-password" required /></label>
            <label className="field-label">Vai trò<select name="role">{Object.entries(roles).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
            <button className="primary-button">Tạo tài khoản</button>
          </fieldset>
        </form>
      </section>
    </>}
  </>
}
