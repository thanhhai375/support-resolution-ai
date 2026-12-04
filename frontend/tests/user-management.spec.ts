import { expect, test, type Page } from '@playwright/test'

const admin = { id: 'admin-id', email: 'admin@company.com', full_name: 'Quản trị CRM', role: 'administrator' }
const engineer = { id: 'engineer-id', email: 'engineer@company.com', full_name: 'Kỹ sư CRM', role: 'technical_approver' }

async function signInAsAdmin(page: Page) {
  const payload = Buffer.from(JSON.stringify({
    sub: admin.email,
    exp: Math.floor(Date.now() / 1000) + 3600,
  })).toString('base64url')

  await page.addInitScript(token => localStorage.setItem('access_token', token), `e30.${payload}.test`)
  await page.route('**/api/auth/me', route => route.fulfill({ json: admin }))
}

test('account actions update the real-data view and survive a reload', async ({ page }) => {
  await signInAsAdmin(page)
  const users = [admin, engineer]
  const revocations = new Set([engineer.email.toUpperCase()])

  await page.route('**/api/auth/users', async route => {
    if (route.request().method() === 'GET') {
      await route.fulfill({ json: users })
      return
    }
    const { password, ...account } = route.request().postDataJSON()
    expect(password).toBe('Password123')
    expect(account).toEqual({ full_name: 'Nhân viên CRM', email: 'staff@company.com', role: 'support_agent' })
    const created = { ...account, id: 'staff-id' }
    users.push(created)
    await route.fulfill({ status: 201, json: created })
  })
  await page.route('**/api/auth/revocations', async route => {
    if (route.request().method() === 'GET') {
      await route.fulfill({ json: {
        users: [...revocations].map(target_id => ({ target_type: 'user', target_id })),
        sources: [],
        cases: [],
      } })
      return
    }
    const { target_type, target_id, reason } = route.request().postDataJSON()
    expect(target_type).toBe('user')
    expect(target_id).toBe(engineer.email)
    expect(reason).toBeTruthy()
    revocations.add(target_id)
    await route.fulfill({ json: { target_type, target_id, reason } })
  })
  await page.route('**/api/auth/revocations/restore', async route => {
    expect(route.request().method()).toBe('POST')
    expect(route.request().postDataJSON()).toEqual({ target_type: 'user', target_id: engineer.email })
    await route.fulfill({ json: { restored: revocations.delete(engineer.email.toUpperCase()) } })
  })

  await page.goto('/user-management')
  const adminRow = page.getByRole('row', { name: /Quản trị CRM/ })
  const engineerRow = page.getByRole('row', { name: /Kỹ sư CRM/ })
  const dialog = page.getByRole('dialog')
  await expect(adminRow).toContainText('Được bảo vệ')
  await expect(adminRow.getByRole('button')).toHaveCount(0)
  await expect(engineerRow).toContainText('Đã vô hiệu hóa')
  await expect(engineerRow.getByRole('button', { name: /Thay đổi vai trò/ })).toBeDisabled()

  await page.getByRole('searchbox').fill('engineer@')
  await page.getByLabel('Lọc theo vai trò').selectOption('ENGINEER')
  await page.getByLabel('Lọc theo trạng thái').selectOption('INACTIVE')
  await expect(engineerRow).toBeVisible()
  await expect(adminRow).toHaveCount(0)
  await page.getByRole('button', { name: 'Xóa bộ lọc' }).click()

  await engineerRow.getByRole('button', { name: /Kích hoạt tài khoản/ }).click()
  await dialog.getByRole('button', { name: 'Kích hoạt lại' }).click()
  await expect(engineerRow).toContainText('Đang hoạt động')
  await expect(page.getByText('Đã kích hoạt lại tài khoản engineer@company.com.')).toBeVisible()

  await engineerRow.getByRole('button', { name: /Vô hiệu hóa tài khoản/ }).click()
  await dialog.getByRole('button', { name: 'Vô hiệu hóa', exact: true }).click()
  await expect(engineerRow).toContainText('Đã vô hiệu hóa')

  await page.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click()
  await dialog.getByLabel('Họ và tên').fill('Nhân viên CRM')
  await dialog.getByLabel('Email').fill('staff@company.com')
  await dialog.getByLabel('Mật khẩu').fill('Password123')
  await dialog.getByRole('button', { name: 'Tạo tài khoản' }).click()
  await expect(page.getByText('Đã tạo tài khoản staff@company.com.')).toBeVisible()
  await expect(page.getByRole('row', { name: /Nhân viên CRM/ })).toBeVisible()

  await page.reload()
  await expect(page.getByText('Hiển thị 3/3 tài khoản')).toBeVisible()
  await expect(engineerRow).toContainText('Đã vô hiệu hóa')
})

test('revocation load errors hide unauthoritative account status and allow retry', async ({ page }) => {
  await signInAsAdmin(page)
  await page.route('**/api/auth/users', route => route.fulfill({ json: [] }))
  let unavailable = true
  await page.route('**/api/auth/revocations', route => unavailable
    ? route.fulfill({ status: 503 })
    : route.fulfill({ json: { users: [], sources: [], cases: [] } }))

  await page.goto('/user-management')
  await expect(page.getByRole('alert')).toContainText('Không tải được danh sách tài khoản')
  await expect(page.getByRole('row')).toHaveCount(0)
  await expect(page.getByText('—', { exact: true })).toHaveCount(3)

  unavailable = false
  await page.getByRole('button', { name: 'Thử lại' }).click()
  await expect(page.getByText('Chưa có tài khoản')).toBeVisible()
  await expect(page.getByText('Hiển thị 0/0 tài khoản')).toBeVisible()
})
