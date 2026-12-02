import { useEffect, useState, type FormEvent } from 'react'
import { useAuth } from '../auth/AuthProvider'
import { isCopilotDemo } from '../services/copilotService'

import { useMemo } from 'react'
import {
  Users,
  UserCheck,
  UserX,
  Search,
  Pencil,
} from 'lucide-react'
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
    <div className="user-management-page">
      <div className="page-title-row">
        <div>
          <h1>Quản lý người dùng</h1>
          <p className="subtitle">
            Quản lý tài khoản và quyền truy cập hệ thống.
          </p>
        </div>
      </div>

      <p className="user-management-notice" role="note">
        Dữ liệu minh họa — chưa kết nối API quản lý
        tài khoản thực tế.
      </p>

      {/* Thống kê tài khoản */}
      <div className="user-stats-grid">
        <section className="panel user-stat-card">
          <span className="user-stat-icon total">
            <Users size={24} />
          </span>
          <div>
            <p>Tổng tài khoản</p>
            <strong>{totalUsers}</strong>
          </div>
        </section>

        <section className="panel user-stat-card">
          <span className="user-stat-icon active">
            <UserCheck size={24} />
          </span>
          <div>
            <p>Đang hoạt động</p>
            <strong>{activeUsers}</strong>
          </div>
        </section>

        <section className="panel user-stat-card">
          <span className="user-stat-icon inactive">
            <UserX size={24} />
          </span>
          <div>
            <p>Đã vô hiệu hóa</p>
            <strong>{inactiveUsers}</strong>
          </div>
        </section>
      </div>

      {/* Danh sách người dùng */}
      <section className="panel user-table-panel">
        <div className="user-table-heading">
          <h2>Danh sách tài khoản</h2>
          <p className="subtitle">
            Tra cứu người dùng theo vai trò và trạng thái.
          </p>
        </div>

        {/* Bộ lọc */}
        <div className="user-table-toolbar">
          <label className="user-search-box">
            <Search size={18} aria-hidden="true" />
            <input
              type="search"
              placeholder="Tìm tên hoặc email..."
              aria-label="Tìm kiếm người dùng"
              value={search}
              onChange={event =>
                setSearch(event.target.value)
              }
            />
          </label>

          <select
            aria-label="Lọc theo vai trò"
            value={roleFilter}
            onChange={event =>
              setRoleFilter(event.target.value)
            }
          >
            <option value="ALL">Tất cả vai trò</option>
            <option value="STAFF">Nhân viên hỗ trợ</option>
            <option value="ENGINEER">Kỹ sư</option>
            <option value="MANAGER">Quản lý</option>
            <option value="ADMIN">Quản trị viên</option>
          </select>

          <select
            aria-label="Lọc theo trạng thái"
            value={statusFilter}
            onChange={event =>
              setStatusFilter(event.target.value)
            }
          >
            <option value="ALL">Tất cả trạng thái</option>
            <option value="ACTIVE">Đang hoạt động</option>
            <option value="INACTIVE">Đã vô hiệu hóa</option>
          </select>

          <button
            type="button"
            className="secondary-button"
            onClick={resetFilters}
          >
            Xóa bộ lọc
          </button>
        </div>

        {/* Bảng tài khoản */}
        <div className="user-table-wrapper">
          <table className="user-management-table">
            <thead>
              <tr>
                <th>Người dùng</th>
                <th>Vai trò</th>
                <th>Trạng thái</th>
                <th>Thao tác</th>
              </tr>
            </thead>

            <tbody>
              {filteredUsers.map(user => (
                <tr key={user.id}>
                  <td>
                    <div className="user-account">
                      <span className="user-avatar">
                        {user.fullName.charAt(0)}
                      </span>

                      <div>
                        <strong>{user.fullName}</strong>
                        <small>{user.email}</small>
                      </div>
                    </div>
                  </td>

                  <td>
                    <span
                      className={`user-role-badge ${user.role.toLowerCase()}`}
                    >
                      {roleLabels[user.role]}
                    </span>
                  </td>

                  <td>
                    <span
                      className={`user-status-badge ${
                        user.isActive
                          ? 'active'
                          : 'inactive'
                      }`}
                    >
                      {user.isActive
                        ? 'Đang hoạt động'
                        : 'Đã vô hiệu hóa'}
                    </span>
                  </td>
                    <td>
                      {user.id === '1' ? (
                        <span className="user-protected-label">
                          Được bảo vệ
                        </span>
                      ) : (
                        <div className="user-row-actions">
                          <button
                            type="button"
                            className="user-action-button edit"
                            title="Thay đổi vai trò"
                            aria-label="Thay đổi vai trò"
                            onClick={() => openRoleModal(user)}
                          >
                            <Pencil size={17} />
                          </button>

                          <button
                            type="button"
                            className={`user-action-button ${
                              user.isActive ? 'disable' : 'enable'
                            }`}
                            title={
                              user.isActive
                                ? 'Vô hiệu hóa tài khoản'
                                : 'Kích hoạt tài khoản'
                            }
                            aria-label={
                            user.isActive
                              ? 'Vô hiệu hóa tài khoản'
                              : 'Kích hoạt tài khoản'
                          }
                          onClick={() => setStatusUser(user)}
                          >
                            {user.isActive ? (
                              <UserX size={18} />
                            ) : (
                              <UserCheck size={18} />
                            )}
                          </button>
                        </div>
                      )}
                    </td>
                </tr>
              ))}

              {filteredUsers.length === 0 && (
                <tr>
                  <td colSpan={4} className="user-empty">
                    Không tìm thấy tài khoản phù hợp.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="user-table-footer" role="status">
          Hiển thị {filteredUsers.length}/{totalUsers} tài khoản
        </div>
      </section>

{editingUser && (
  <div
    className="modal-backdrop"
    onMouseDown={event => {
      if (event.target === event.currentTarget) {
        setEditingUser(null)
      }
    }}
  >
    <section
      className="dialog-card user-role-modal"
      role="dialog"
      aria-modal="true"
      aria-labelledby="user-role-modal-title"
      onKeyDown={event => {
        if (event.key === 'Escape') {
          setEditingUser(null)
        }
      }}
    >
      <div className="dialog-heading">
        <div>
          <span className="dialog-kicker">
            QUẢN TRỊ PHÂN QUYỀN
          </span>
          <h2 id="user-role-modal-title">
            Thay đổi vai trò
          </h2>
        </div>

        <button
          type="button"
          className="secondary-button"
          aria-label="Đóng"
          onClick={() => setEditingUser(null)}
        >
          ×
        </button>
      </div>

      <div className="user-account">
        <span className="user-avatar">
          {editingUser.fullName.charAt(0)}
        </span>

        <div>
          <strong>{editingUser.fullName}</strong>
          <small>{editingUser.email}</small>
        </div>
      </div>

      <div className="field-label">
        Vai trò hiện tại
        <span
          className={`user-role-badge ${editingUser.role.toLowerCase()}`}
        >
          {roleLabels[editingUser.role]}
        </span>
      </div>

      <label className="field-label">
        Vai trò mới

        <select
          autoFocus
          value={newRole}
          onChange={event =>
            setNewRole(event.target.value as UserRole)
          }
        >
          <option value="STAFF">
            Nhân viên hỗ trợ (STAFF)
          </option>
          <option value="ENGINEER">
            Kỹ sư (ENGINEER)
          </option>
          <option value="MANAGER">
            Quản lý (MANAGER)
          </option>
          <option value="ADMIN">
            Quản trị viên (ADMIN)
          </option>
        </select>
      </label>

      <p className="user-management-notice">
        Thay đổi chỉ áp dụng trên dữ liệu minh họa,
        chưa cập nhật quyền thực tế trên Backend.
      </p>

      <div className="form-actions">
        <button
          type="button"
          className="secondary-button"
          onClick={() => setEditingUser(null)}
        >
          Hủy
        </button>

        <button
          type="button"
          className="primary-button"
          onClick={saveRole}
          disabled={newRole === editingUser.role}
        >
          Áp dụng minh họa
        </button>
      </div>
    </section>
  </div>
)}

{statusUser && (
  <div
    className="modal-backdrop"
    onMouseDown={event => {
      if (event.target === event.currentTarget) {
        setStatusUser(null)
      }
    }}
  >
    <section
      className="dialog-card user-status-modal"
      role="dialog"
      aria-modal="true"
      aria-labelledby="user-status-modal-title"
      onKeyDown={event => {
        if (event.key === 'Escape') {
          setStatusUser(null)
        }
      }}
    >
      <div className="dialog-heading">
        <span
          className={`user-status-modal-icon ${
            statusUser.isActive ? 'danger' : 'success'
          }`}
        >
          {statusUser.isActive ? (
            <UserX size={28} />
          ) : (
            <UserCheck size={28} />
          )}
        </span>

        <button
          type="button"
          className="secondary-button"
          aria-label="Đóng"
          onClick={() => setStatusUser(null)}
        >
          ×
        </button>
      </div>

      <div className="user-status-modal-content">
        <h2 id="user-status-modal-title">
          {statusUser.isActive
            ? 'Vô hiệu hóa tài khoản?'
            : 'Kích hoạt lại tài khoản?'}
        </h2>

        <p>
          {statusUser.isActive
            ? 'Bạn có chắc chắn muốn vô hiệu hóa tài khoản này không?'
            : 'Bạn có muốn khôi phục trạng thái hoạt động của tài khoản này không?'}
        </p>
      </div>

      <div className="user-account">
        <span className="user-avatar">
          {statusUser.fullName.charAt(0)}
        </span>

        <div>
          <strong>{statusUser.fullName}</strong>
          <small>{statusUser.email}</small>
        </div>
      </div>

      <div className="user-status-preview">
        <span
          className={`user-status-badge ${
            statusUser.isActive ? 'active' : 'inactive'
          }`}
        >
          {statusUser.isActive
            ? 'Đang hoạt động'
            : 'Đã vô hiệu hóa'}
        </span>

        <span aria-hidden="true">→</span>

        <span
          className={`user-status-badge ${
            statusUser.isActive ? 'inactive' : 'active'
          }`}
        >
          {statusUser.isActive
            ? 'Đã vô hiệu hóa'
            : 'Đang hoạt động'}
        </span>
      </div>

      <p className="user-management-notice">
        Thao tác chỉ áp dụng trên dữ liệu minh họa,
        chưa thay đổi quyền truy cập thực tế trên Backend.
      </p>

      <div className="form-actions">
        <button
          type="button"
          className="secondary-button"
          autoFocus
          onClick={() => setStatusUser(null)}
        >
          Hủy
        </button>

        <button
          type="button"
          className={`user-confirm-button ${
            statusUser.isActive ? 'danger' : 'success'
          }`}
          onClick={toggleUserStatus}
        >
          {statusUser.isActive
            ? 'Vô hiệu hóa'
            : 'Kích hoạt lại'}
        </button>
      </div>
    </section>
  </div>
)}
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
