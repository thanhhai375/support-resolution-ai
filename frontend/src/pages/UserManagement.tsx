import { useEffect, useState, type FormEvent } from 'react'
import { useAuth } from '../auth/AuthProvider'
import { isCopilotDemo } from '../services/copilotService'

const roles = {
  support_agent: 'STAFF',
  technical_approver: 'ENGINEER',
  knowledge_steward: 'MANAGER',
  administrator: 'ADMIN',
}
type Account = { id: string; email: string; full_name: string; role: keyof typeof roles }
const base = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

export default function UserManagement() {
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
