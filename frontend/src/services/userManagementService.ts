import { normalizeRole, type UserRole } from '../auth/token'

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ?? ''
).replace(/\/$/, '')

export interface RevokedUser {
  target_type: 'user'
  target_id: string
  reason: string
  revoked_at: string
  cache_cleanup_due_at: string
  cache_cleaned: boolean
}

async function request(
  path: string,
  token: string | null,
  init?: RequestInit
): Promise<Response> {
  if (!token) {
    throw new Error('Bạn chưa đăng nhập.')
  }

  const timeout = AbortSignal.timeout(15000)
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: {
        Authorization: `Bearer ${token}`,
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      },
      signal: init?.signal ? AbortSignal.any([init.signal, timeout]) : timeout,
      cache: 'no-store',
    })
  } catch {
    throw new Error(timeout.aborted ? 'Máy chủ phản hồi quá thời gian chờ.' : 'Không thể kết nối máy chủ.')
  }

  if (response.status === 403) {
    throw new Error('Chỉ ADMIN được thực hiện thao tác này.')
  }

  if (response.status === 401) {
    throw new Error('Phiên đăng nhập không hợp lệ.')
  }

  if (init?.method === 'PATCH' && !response.ok) {
    if (response.status === 400) throw new Error('Không thể đổi vai trò của tài khoản được bảo vệ hoặc tài khoản của bạn.')
    if (response.status === 404) throw new Error('Không tìm thấy tài khoản này.')
    if (response.status === 422) throw new Error('Thông tin tài khoản hoặc vai trò không hợp lệ.')
    if (response.status >= 500) throw new Error('Máy chủ không thể xác nhận thay đổi vai trò. Vui lòng tải lại danh sách.')
  }

  if (response.status === 409 && path === '/api/auth/users' && init?.method === 'POST') {
    throw new Error('Email này đã được đăng ký.')
  }

  if (!response.ok) {
    throw new Error(
      `Không thể xử lý yêu cầu: HTTP ${response.status}`
    )
  }

  return response
}

export async function getRevokedUsers(
  token: string | null,
  signal?: AbortSignal,
): Promise<RevokedUser[]> {
  const response = await request(
    '/api/auth/revocations',
    token,
    { signal },
  )

  const payload = await response.json()

  if (!Array.isArray(payload?.users) || payload.users.some(
    (user: Partial<RevokedUser> | null) => user?.target_type !== 'user' ||
      typeof user.target_id !== 'string' ||
      !user.target_id.trim(),
  )) {
    throw new Error('Dữ liệu thu hồi quyền không hợp lệ.')
  }

  return payload.users
}

export async function revokeUserAccess(
  token: string | null,
  email: string,
  reason: string
): Promise<RevokedUser> {
  const response = await request(
    '/api/auth/revocations',
    token,
    {
      method: 'POST',
      body: JSON.stringify({
        target_type: 'user',
        target_id: email.trim().toLowerCase(),
        reason: reason.trim(),
      }),
    }
  )

  return response.json()
}

export async function restoreUserAccess(
  token: string | null,
  email: string
): Promise<boolean> {
  const response = await request(
    '/api/auth/revocations/restore',
    token,
    {
      method: 'POST',
      body: JSON.stringify({
        target_type: 'user',
        target_id: email.trim().toLowerCase(),
      }),
    }
  )

  const payload = await response.json()

  if (typeof payload?.restored !== 'boolean') {
    throw new Error('Phản hồi kích hoạt lại tài khoản không hợp lệ.')
  }

  return payload.restored
}

export type ServerUserRole =
  | 'support_agent'
  | 'technical_approver'
  | 'knowledge_steward'
  | 'administrator'

interface ServerUser {
  id: string
  email: string
  full_name: string
  role: UserRole
}

interface ManagedAccount extends ServerUser {
  is_protected: boolean
}

export interface CreateUserInput {
  full_name: string
  email: string
  password: string
  role: ServerUserRole
}

export async function getUsers(
  token: string | null,
  signal?: AbortSignal,
): Promise<ManagedAccount[]> {
  const response = await request(
    '/api/auth/users',
    token,
    { signal },
  )

  const payload = await response.json()

  if (!Array.isArray(payload)) {
    throw new Error('Danh sách người dùng không hợp lệ.')
  }

  return payload.map(parseManagedAccount)
}

export async function updateUserRole(token: string | null, id: string, role: UserRole): Promise<ManagedAccount> {
  if (!id.trim() || !role || normalizeRole(role) !== role) {
    throw new Error('Thông tin tài khoản hoặc vai trò không hợp lệ.')
  }
  const response = await request(`/api/auth/users/${encodeURIComponent(id)}`, token, {
    method: 'PATCH',
    body: JSON.stringify({ role }),
  })
  const account = parseManagedAccount(await response.json().catch(() => null))
  if (account.id !== id || account.role !== role || account.is_protected) {
    throw new Error('Máy chủ chưa xác nhận vai trò mới. Vui lòng tải lại danh sách.')
  }
  return account
}

export async function createUser(
  token: string | null,
  input: CreateUserInput
): Promise<ServerUser> {
  const response = await request(
    '/api/auth/users',
    token,
    {
      method: 'POST',
      body: JSON.stringify(input),
    }
  )

  return parseUser(await response.json())
}

function parseManagedAccount(value: unknown): ManagedAccount {
  const user = parseUser(value)
  if (!value || typeof value !== 'object' || !('is_protected' in value) || typeof value.is_protected !== 'boolean') {
    throw new Error('Dữ liệu tài khoản không hợp lệ.')
  }
  return { ...user, is_protected: value.is_protected }
}

function parseUser(value: unknown): ServerUser {
  if (typeof value === 'object' && value !== null) {
    const { id, email, full_name, role } = value as Record<string, unknown>
    const normalizedRole = normalizeRole(role)
    if (typeof id === 'string' && id.trim() && typeof email === 'string' && email.trim() && typeof full_name === 'string' && normalizedRole) {
      return { id, email, full_name, role: normalizedRole }
    }
  }

  throw new Error('Dữ liệu tài khoản không hợp lệ.')
}
