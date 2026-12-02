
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

  const response = await fetch(
    `${API_BASE_URL}${path}`,
    {
      ...init,
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
      },
      signal: AbortSignal.timeout(15000),
    }
  )

  if (response.status === 403) {
    throw new Error('Chỉ ADMIN được thực hiện thao tác này.')
  }

  if (response.status === 401) {
    throw new Error('Phiên đăng nhập không hợp lệ.')
  }

  if (!response.ok) {
    throw new Error(
      `Không thể xử lý yêu cầu: HTTP ${response.status}`
    )
  }

  return response
}

export async function getRevokedUsers(
  token: string | null
): Promise<RevokedUser[]> {
  const response = await request(
    '/api/auth/revocations',
    token
  )

  const payload = await response.json()

  if (!Array.isArray(payload?.users)) {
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
): Promise<void> {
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

  if (payload?.restored !== true) {
    throw new Error(
      'Không tìm thấy tài khoản đang bị thu hồi quyền.'
    )
  }
}
