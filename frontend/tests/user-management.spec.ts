import { expect, test, type Page } from '@playwright/test'

const admin = { id: 'admin-id', email: 'admin@company.com', full_name: 'Quản trị CRM', role: 'ADMIN', legacy_role: 'administrator', is_protected: true }
const engineer = { id: 'engineer-id', email: 'engineer@company.com', full_name: 'Kỹ sư CRM', role: 'ENGINEER', legacy_role: 'technical_approver', is_protected: false }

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
  let refreshes = 0
  await page.route('**/api/v1/dashboard/summary', route => { refreshes++; return route.fulfill({ status: 204 }) })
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
    const created = { ...account, id: 'staff-id', is_protected: false }
    users.push({ ...created, role: 'STAFF', legacy_role: account.role })
    await route.fulfill({ status: 201, json: { ...account, id: created.id } })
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
  await expect(engineerRow.getByRole('button', { name: /Thay đổi vai trò/ })).toBeEnabled()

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

  await expect.poll(() => refreshes).toBe(2)
  await engineerRow.getByRole('button', { name: /Vô hiệu hóa tài khoản/ }).click()
  await dialog.getByRole('button', { name: 'Vô hiệu hóa', exact: true }).click()
  await expect(engineerRow).toContainText('Đã vô hiệu hóa')

  await expect.poll(() => refreshes).toBe(3)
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

test('role PATCH requires confirmation, protects self and protected users, and refreshes only after success', async ({ page }) => {
  await signInAsAdmin(page)
  const protectedUser = { ...engineer, id: 'locked', full_name: 'QA Protected', email: 'locked@example.test', is_protected: true }
  const target = { ...engineer }
  let attempts = 0
  let summaries = 0
  let budgets = 0
  await page.route('**/api/v1/dashboard/summary', route => { summaries++; return route.fulfill({ status: 204 }) })
  await page.route('**/api/v1/copilot/budget', route => {
    budgets++
    return route.fulfill({ json: {
      year_month: '2026-12', package_count: 7, max_monthly_packages: 800,
      total_calls: 8, max_monthly_calls: 1600, estimated_cost_vnd: 0, max_monthly_cost_vnd: 800000,
    } })
  })
  await page.route('**/api/auth/users', route => route.fulfill({ json: [
    { ...admin, is_protected: false }, protectedUser, target,
  ] }))
  await page.route('**/api/auth/revocations', route => route.fulfill({ json: { users: [], sources: [], cases: [] } }))
  await page.route('**/api/auth/users/*', route => {
    expect(route.request().method()).toBe('PATCH')
    expect(new URL(route.request().url()).pathname).toBe('/api/auth/users/' + engineer.id)
    expect(route.request().postDataJSON()).toEqual({ role: 'MANAGER' })
    if (++attempts === 1) return route.fulfill({ status: 403, json: {} })
    target.role = 'MANAGER'
    target.legacy_role = 'knowledge_steward'
    return route.fulfill({ json: target })
  })
  await page.goto('/user-management')
  for (const name of [/Quản trị CRM/, /QA Protected/]) {
    const row = page.getByRole('row', { name })
    await expect(row).toContainText('Được bảo vệ')
    await expect(row.getByRole('button')).toHaveCount(0)
  }
  const managers = page.locator('.user-role-summary dl > div').filter({ hasText: 'Người quản trị tri thức' }).locator('dd')
  const row = page.getByRole('row', { name: /Kỹ sư CRM/ })
  await expect(managers).toHaveText('0')
  await row.getByRole('button', { name: /Thay đổi vai trò/ }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Vai trò mới').selectOption('MANAGER')
  await dialog.getByRole('button', { name: 'Lưu thay đổi' }).click()
  await expect(dialog).toContainText('Xác nhận đổi vai trò?')
  expect(attempts).toBe(0)
  const confirm = dialog.getByRole('button', { name: 'Xác nhận', exact: true })
  await confirm.click()
  await expect(dialog.getByRole('alert')).toContainText('Chỉ ADMIN')
  await expect(page.getByText(/Đã đổi vai trò của/)).toHaveCount(0)
  await expect(managers).toHaveText('0')
  expect([summaries, budgets]).toEqual([1, 1])
  await confirm.click()
  await expect(page.getByText('Đã đổi vai trò của engineer@company.com.')).toBeVisible()
  await expect(row).toContainText('Người quản trị tri thức')
  await expect(managers).toHaveText('1')
  await expect.poll(() => [attempts, summaries, budgets]).toEqual([2, 2, 2])
})
