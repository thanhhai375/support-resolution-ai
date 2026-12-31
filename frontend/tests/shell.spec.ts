import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'

function jwt(expiresInSeconds = 3600) {
  const encode = (value: object) => Buffer.from(JSON.stringify(value)).toString('base64url')
  return `${encode({ alg: 'HS256', typ: 'JWT' })}.${encode({ sub: 'admin@supportai.vn', exp: Math.floor(Date.now() / 1000) + expiresInSeconds })}.test-signature`
}

async function session(page: Page, token = jwt()) {
  await page.addInitScript(value => localStorage.setItem('access_token', value), token)
}

test.beforeEach(async ({ page }) => {
  const ticket = {
    id: '6ef321ff-2b4b-4106-8ea7-b5361e121024', ticket_number: 'TK-1024', subject: 'Không thể đăng nhập vào tài khoản',
    status: 'OPEN', priority: 'MEDIUM', created_at: '2026-12-12T00:00:00Z',
  }
  const rows = [ticket, { ...ticket, id: '5b3889a0-98e0-45bd-8322-bafb66b21022',
    ticket_number: 'TK-1022', subject: 'Động cơ quá nhiệt', priority: 'CRITICAL' }]
  const notes: { id: string, content: string, createdAt: string }[] = []
  await page.route('**/api/auth/me', route => route.fulfill({ json: {
    id: 'admin', email: 'admin@supportai.vn', role: 'administrator', full_name: 'QA',
  } }))
  await page.route('**/api/auth/revoke', route => route.fulfill({ status: 204 }))
  await page.route('**/api/tickets?*', route => route.fulfill({ json: { items: rows } }))
  await page.route('**/api/tickets/options', route => route.fulfill({ json: { products: [], categories: [] } }))
  await page.route('**/api/tickets', route => {
    expect(route.request().method()).toBe('POST')
    const created = { ...ticket, ...route.request().postDataJSON(), id: 'new', ticket_number: 'TK-1025', created_at: new Date().toISOString() }
    rows.unshift(created)
    return route.fulfill({ status: 201, json: { data: created } })
  })
  await page.route('**/api/tickets/' + ticket.id, route => {
    if (route.request().method() === 'PATCH') {
      expect(route.request().postDataJSON()).toEqual({ status: 'IN_PROGRESS' })
      ticket.status = 'IN_PROGRESS'
      return route.fulfill({ json: { data: ticket } })
    }
    return route.fulfill({ json: ticket })
  })
  await page.route('**/api/tickets/*/notes', route => {
    if (route.request().method() === 'GET') return route.fulfill({ json: notes })
    expect(route.request().postDataJSON()).toEqual({ content: 'Ghi chú QA' })
    const note = { id: 'note', content: route.request().postDataJSON().content, createdAt: new Date().toISOString() }
    notes.push(note)
    return route.fulfill({ status: 201, json: note })
  })
  await page.route('**/api/knowledge/passages?*', route => route.fulfill({ json: { items: [], total: 0 } }))
})

for (const path of ['/', '/dashboard', '/tickets?search=TK-1024', '/ai-settings', '/analytics', '/knowledge-base', '/unknown']) {
  test(`unauthenticated ${path} redirects without mounting workspace`, async ({ page }) => {
    let ticketRequests = 0
    page.on('request', request => { if (new URL(request.url()).pathname === '/api/tickets') ticketRequests++ })
    await page.goto(path)
    await expect(page).toHaveURL('/login')
    await expect(page.getByRole('heading', { name: 'Đăng nhập hệ thống' })).toBeVisible()
    await expect(page.getByRole('navigation')).toHaveCount(0)
    expect(ticketRequests).toBe(0)
  })
}

for (const token of ['broken-token', 'a.b.c', jwt(-60)]) {
  test(`invalid or expired session ${token.slice(0, 12)} redirects`, async ({ page }) => {
    await session(page, token)
    await page.goto('/tickets')
    await expect(page).toHaveURL('/login')
    await expect.poll(() => page.evaluate(() => localStorage.getItem('access_token'))).toBeNull()
  })
}

test('login stores JWT, returns to intended route and logout protects history', async ({ page }) => {
  const token = jwt()
  await page.route('**/api/auth/login', async route => {
    expect(route.request().postDataJSON()).toEqual({ email: 'admin@supportai.vn', password: 'Secret123' })
    await route.fulfill({ json: { access_token: token, token_type: 'bearer' } })
  })
  await page.goto('/tickets?search=TK-1024')
  await page.getByLabel('Email công ty', { exact: true }).fill('admin@supportai.vn')
  await page.getByLabel('Mật khẩu', { exact: true }).fill('Secret123')
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click()
  await expect(page).toHaveURL('/tickets?search=TK-1024')
  await expect(page.getByRole('row')).toHaveCount(2)
  expect(await page.evaluate(() => localStorage.getItem('access_token'))).toBe(token)
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Danh sách ticket' })).toBeVisible()
  await page.getByRole('link', { name: 'Live Dashboard', exact: true }).click()
  await page.getByRole('button', { name: 'Đăng xuất' }).click()
  await expect(page).toHaveURL('/login')
  expect(await page.evaluate(() => localStorage.getItem('access_token'))).toBeNull()
  await page.goBack()
  await expect(page).toHaveURL('/login')
})

test('failed login displays error and never creates a session', async ({ page }) => {
  await page.route('**/api/auth/login', route => route.fulfill({ status: 401, json: { detail: 'Incorrect email or password' } }))
  await page.goto('/login')
  await page.getByLabel('Email công ty', { exact: true }).fill('admin@supportai.vn')
  await page.getByLabel('Mật khẩu', { exact: true }).fill('Wrong123')
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click()
  await expect(page.getByRole('alert')).toHaveText('Email hoặc mật khẩu không đúng.')
  await expect(page).toHaveURL('/login')
  expect(await page.evaluate(() => localStorage.getItem('access_token'))).toBeNull()
})

test('normal mode rejects demo tokens and hides demo sign-in', async ({ page }) => {
  const token = jwt()
  const parts = token.split('.')
  const payload = JSON.parse(Buffer.from(parts[1], 'base64url').toString()) as Record<string, unknown>
  parts[1] = Buffer.from(JSON.stringify({ ...payload, demo: true })).toString('base64url')
  await session(page, parts.join('.'))
  await page.goto('/dashboard')
  await expect(page).toHaveURL('/login')
  await expect(page.getByRole('button', { name: 'Điền tài khoản demo' })).toHaveCount(0)
})

test('navigation uses history without reloading or losing ticket changes', async ({ page }) => {
  await session(page)
  await page.goto('/dashboard')
  await expect(page.getByRole('heading', { name: 'Chào mừng đến với Song Nhật' })).toBeVisible()
  await page.evaluate(() => { (window as Window & { documentMarker?: string }).documentMarker = 'same-document' })
  await page.getByRole('link', { name: 'Ticket Feed', exact: true }).click()
  await page.getByRole('button', { name: 'Tạo ticket', exact: false }).first().click()
  await page.getByLabel('Tiêu đề ticket').fill('Ticket giữ nguyên khi chuyển trang')
  await page.getByLabel('Tên khách hàng').fill('Khách hàng thử nghiệm')
  await page.getByRole('dialog').getByRole('button', { name: 'Tạo ticket', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Ticket giữ nguyên khi chuyển trang' })).toBeVisible()
  await page.getByRole('link', { name: 'AI Settings', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Cài đặt AI' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'AI Settings', exact: true })).toHaveAttribute('aria-current', 'page')
  await page.goBack()
  await expect(page).toHaveURL('/tickets')
  await expect(page.getByRole('button', { name: 'Ticket giữ nguyên khi chuyển trang' })).toBeVisible()
  expect(await page.evaluate(() => (window as Window & { documentMarker?: string }).documentMarker)).toBe('same-document')
})

test('active session expiration redirects automatically', async ({ page }) => {
  await page.clock.install()
  await session(page, jwt(30))
  await page.goto('/dashboard')
  await expect(page.getByRole('heading', { name: 'Chào mừng đến với Song Nhật' })).toBeVisible()
  await page.clock.fastForward(31_000)
  await expect(page).toHaveURL('/login')
})

test('sessionStorage token does not authorize a session', async ({ page }) => {
  await page.addInitScript(token => sessionStorage.setItem('access_token', token), jwt())
  await page.goto('/knowledge-base')
  await expect(page).toHaveURL('/login')
})

test('knowledge base uses protected layout', async ({ page }) => {
  await session(page)
  await page.goto('/dashboard')
  await page.getByRole('link', { name: 'Knowledge Base', exact: true }).click()
  await expect(page).toHaveURL('/knowledge-base')
  await expect(page.getByRole('heading', { name: 'Kho tri thức kỹ thuật' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Knowledge Base' })).toHaveAttribute('aria-current', 'page')
  await page.getByLabel('Tìm đoạn trích').fill('biến tần')
  await expect(page.getByRole('heading', { name: 'Không tìm thấy đoạn trích' })).toBeVisible()
})

for (const width of [320, 390, 768, 1440]) {
  test(`responsive shell ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 900 })
    await session(page)
    await page.goto('/dashboard')
    await expect(page.getByRole('heading', { name: 'Chào mừng đến với Song Nhật' })).toBeVisible()
    if (width <= 720) {
      await expect(page.getByRole('navigation', { name: 'Điều hướng chính' })).not.toBeVisible()
      await page.getByRole('button', { name: 'Mở menu điều hướng' }).click()
      await expect(page.getByRole('dialog', { name: 'Workspace' })).toBeVisible()
      await page.keyboard.press('Escape')
      await expect(page.getByRole('button', { name: 'Mở menu điều hướng' })).toBeFocused()
      await page.getByRole('button', { name: 'Mở menu điều hướng' }).click()
    }
    await page.getByRole('link', { name: 'Ticket Feed', exact: true }).click()
    await expect(page).toHaveURL('/tickets')
    if (width <= 720) await expect(page.getByRole('navigation', { name: 'Điều hướng chính' })).not.toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    expect(await page.evaluate(() => window.scrollY)).toBe(0)
    await page.screenshot({ path: testInfo.outputPath(`shell-${width}.png`), fullPage: true })
  })
}

test('ticket detail supports internal notes, status updates and persistence', async ({ page }, testInfo) => {
  await session(page)
  await page.goto('/tickets/TK-1024')
  await expect(page.getByRole('heading', { name: 'Không thể đăng nhập vào tài khoản' })).toBeVisible()
  await expect(page.getByText(/Dùng gợi ý|Gợi ý minh họa|Đề xuất xử lý|AI[_ ]Solved/i)).toHaveCount(0)
  await expect(page.getByRole('checkbox')).toHaveCount(0)
  await expect(page.getByText('Lưu ghi chú nội bộ sẽ vô hiệu hóa phê duyệt hiện hành.')).toBeVisible()
  await page.getByPlaceholder('Nhập ghi chú nội bộ...').fill('Ghi chú QA')
  await expect(page.getByLabel('Ghi chú nội bộ')).not.toBeEmpty()
  await page.getByRole('button', { name: 'Lưu ghi chú nội bộ' }).click()
  await expect(page.getByLabel('Ghi chú nội bộ')).toBeEmpty()
  await expect(page.locator('.agent-message')).toHaveCount(1)
  await page.getByLabel('Trạng thái', { exact: true }).selectOption('PROCESSING')
  await expect(page.getByText('Đã lưu thay đổi ticket vào Backend.')).toBeVisible()
  await page.reload()
  await expect(page.locator('.agent-message')).toHaveCount(1)
  await expect(page.getByLabel('Trạng thái', { exact: true })).toHaveValue('PROCESSING')
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: testInfo.outputPath('ticket-detail.png'), fullPage: true })
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
})

test('reference screens render and ticket filters work', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/login')
  await page.screenshot({ path: testInfo.outputPath('login.png'), fullPage: true })
  await page.evaluate(token => localStorage.setItem('access_token', token), jwt())
  await page.goto('/dashboard')
  await expect(page.getByRole('heading', { name: 'Chào mừng đến với Song Nhật' })).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath('dashboard.png'), fullPage: true })
  await page.getByRole('link', { name: 'Analytics', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Báo cáo & Thống kê' })).toBeVisible()
  await expect(page.getByText(/AI[_ ]Solved|Thời gian phản hồi trung bình/i)).toHaveCount(0)
  await page.screenshot({ path: testInfo.outputPath('analytics.png'), fullPage: true })
  await page.getByRole('link', { name: 'Ticket Feed', exact: true }).click()
  await page.getByLabel('Lọc mức ưu tiên').selectOption('URGENT')
  await expect(page.getByRole('row')).toHaveCount(2)
  await expect(page.getByRole('button', { name: 'TK-1022', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'TK-1022', exact: true }).click()
  await expect(page).toHaveURL('/tickets/TK-1022')
})
