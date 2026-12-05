import { expect, test, type Page } from '@playwright/test'

const endpoint = '**/api/v1/admin/dashboard/kpis'
const usefulLabel = 'Tỷ lệ hỗ trợ hữu ích'
const escalationLabel = 'Tỷ lệ chuyển tuyến kỹ sư'
const { CRM79_LIVE_ADMIN_EMAIL: liveEmail, CRM79_LIVE_ADMIN_PASSWORD: livePassword } = process.env

// Live runs use a real access token, so keep it out of test traces.
test.use({ trace: liveEmail && livePassword ? 'off' : 'retain-on-failure' })

const full = {
  useful_assistance_rate: 100, escalation_rate: 100,
  total_packages: 5, useful_packages: 5, escalated_packages: 5, total_tickets: 19,
}
const empty = {
  useful_assistance_rate: 0, escalation_rate: 0,
  total_packages: 0, useful_packages: 0, escalated_packages: 0, total_tickets: 0,
}

const card = (page: Page, label: string) => page.locator('.stat-card').filter({ hasText: label })
const value = (page: Page, label: string) => card(page, label).locator('.stat-value > span').first()

async function mockWorkspace(page: Page, role = 'administrator') {
  const email = 'crm79@example.com'
  const claims = Buffer.from(JSON.stringify({ sub: email, exp: Math.floor(Date.now() / 1000) + 3600 })).toString('base64url')
  const token = `e30.${claims}.test`
  const ticket = { id: 'ticket-kpi', ticket_number: 'TK-79', subject: 'Ticket CRM-79', status: 'PENDING_REVIEW' }
  await page.addInitScript(value => localStorage.setItem('access_token', value), token)
  await page.route('**/api/auth/me', route => route.fulfill({ json: { id: 'crm79', email, full_name: 'CRM-79', role } }))
  await page.route('**/api/tickets?*', route => route.fulfill({ json: { items: [ticket] } }))
  await page.route('**/api/tickets/options', route => route.fulfill({ json: { products: [], categories: [] } }))
  await page.route('**/api/tickets/ticket-kpi', route => route.fulfill({ json: ticket }))
  await page.route('**/api/tickets/ticket-kpi/notes', route => route.fulfill({ json: [] }))
  return token
}

test('loads both rates and shares the result with Analytics under reduced motion', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const token = await mockWorkspace(page)
  let requests = 0
  let release!: () => void
  const pending = new Promise<void>(resolve => { release = resolve })
  await page.route(endpoint, async route => {
    requests++
    expect(route.request().headers().authorization).toBe(`Bearer ${token}`)
    await pending
    await route.fulfill({ json: full })
  })

  await page.goto('/dashboard')
  await expect(card(page, usefulLabel).locator('.stat-value--loading')).toBeVisible()
  await expect(card(page, escalationLabel).locator('.stat-value--loading')).toBeVisible()
  release()
  await expect(value(page, usefulLabel)).toHaveText('100%')
  await expect(value(page, escalationLabel)).toHaveText('100%')
  await expect(card(page, usefulLabel)).toContainText('Mục tiêu ≥ 80% · 5/5 gói')
  await expect(card(page, escalationLabel)).toContainText('5/5 gói')
  await expect(page.locator('.rfp-kpi-section .stat-value--counting')).toHaveCount(0)

  await page.getByRole('link', { name: 'Analytics', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Hiệu quả hỗ trợ AI' }).getByText('100%', { exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'Live Dashboard', exact: true }).click()
  await expect(value(page, usefulLabel)).toHaveText('100%')
  expect(requests).toBe(1)
})

for (const scenario of [
  { name: 'packages with zero rates', data: { ...empty, total_packages: 5, total_tickets: 19 }, useful: '0%', escalation: '0%', hint: '0/5 gói' },
  { name: 'only tickets', data: { ...empty, total_tickets: 19 }, useful: '—', escalation: '0%', hint: 'trên 19 ticket' },
  { name: 'no packages or tickets', data: empty, useful: '—', escalation: '—', hint: 'Chưa có gói Copilot hoặc ticket' },
]) {
  test(`renders the correct denominators for ${scenario.name}`, async ({ page }) => {
    await mockWorkspace(page)
    await page.route(endpoint, route => route.fulfill({ json: scenario.data }))
    await page.goto('/dashboard')
    await expect(card(page, escalationLabel)).toContainText(scenario.hint)
    await expect(value(page, usefulLabel)).toHaveText(scenario.useful)
    await expect(value(page, escalationLabel)).toHaveText(scenario.escalation)
    if (scenario.useful === '—') await expect(card(page, usefulLabel)).toContainText('Chưa có gói Copilot')
  })
}

for (const [status, message] of [
  [401, 'Vui lòng đăng nhập lại.'],
  [403, 'Bạn không có quyền xem dữ liệu KPI.'],
  [503, 'Không tải được dữ liệu KPI.'],
] as const) {
  test(`isolates HTTP ${status} from ticket metrics`, async ({ page }) => {
    await mockWorkspace(page)
    await page.route(endpoint, route => route.fulfill({ status }))
    await page.goto('/dashboard')
    await expect(card(page, usefulLabel)).toContainText(message)
    await expect(card(page, escalationLabel)).toContainText(message)
    await expect(value(page, usefulLabel)).toHaveText('—')
    await expect(value(page, escalationLabel)).toHaveText('—')
    await expect(value(page, 'Tổng số ticket')).toHaveText('1')
  })
}

test('a manager can open both reports without requesting administrator KPIs', async ({ page }) => {
  await mockWorkspace(page, 'knowledge_steward')
  let requests = 0
  await page.route(endpoint, route => { requests++; return route.fulfill({ json: full }) })
  await page.goto('/dashboard')
  await expect(card(page, usefulLabel)).toContainText('Chỉ Quản trị viên')
  await page.getByRole('link', { name: 'Analytics', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Hiệu quả hỗ trợ AI' })).toContainText('Chỉ Quản trị viên')
  expect(requests).toBe(0)
})

test('refreshes after returning to Dashboard, a late package save and F5', async ({ page }) => {
  await mockWorkspace(page)
  let data = full
  let requests = 0
  await page.route(endpoint, route => { requests++; return route.fulfill({ json: data }) })
  let saved = false
  await page.route('**/api/tickets/ticket-kpi/copilot/approval', route => saved
    ? route.fulfill({ json: { intent: 'DOCUMENT_REQUEST', draft: 'Bản nháp', status: 'HOLD', approval_status: 'PENDING' } })
    : route.fulfill({ status: 404, json: { detail: "No Copilot approval package found for ticket 'ticket-kpi'" } }))
  let finishGeneration!: () => void
  const generation = new Promise<void>(resolve => { finishGeneration = resolve })
  await page.route('**/api/tickets/ticket-kpi/copilot/generate', async route => {
    await generation
    saved = true
    data = { ...full, total_packages: 6, escalation_rate: 83.33, useful_assistance_rate: 83.33 }
    await route.fulfill({ json: { intent: 'DOCUMENT_REQUEST', draft: 'Bản nháp', status: 'HOLD' } })
  })

  await page.goto('/dashboard')
  await expect(value(page, usefulLabel)).toHaveText('100%')
  await page.getByRole('link', { name: 'Ticket Feed', exact: true }).click()
  await page.getByRole('button', { name: 'TK-79', exact: true }).click()
  await page.getByRole('button', { name: 'Tạo bản nháp' }).click()
  await expect(page.getByText('Đang tạo bản nháp…')).toBeVisible()
  await page.getByRole('link', { name: 'Live Dashboard', exact: true }).click()
  await expect(value(page, usefulLabel)).toHaveText('100%')
  expect(requests).toBe(2)
  finishGeneration()
  await expect(value(page, usefulLabel)).toHaveText('83,33%')
  await expect(value(page, escalationLabel)).toHaveText('83,33%')
  expect(requests).toBe(3)
  data = { ...data, useful_assistance_rate: 66.67, useful_packages: 4 }
  await page.reload()
  await expect(value(page, usefulLabel)).toHaveText('66,67%')
  await expect(value(page, escalationLabel)).toHaveText('83,33%')
  expect(requests).toBe(4)
})

test('renders Dashboard and Analytics from the live administrator endpoint', async ({ page, request }) => {
  test.skip(!liveEmail || !livePassword, 'Set the local Administrator credentials to run the live API test.')

  const login = await request.post('/api/auth/login', { data: { email: liveEmail, password: livePassword } })
  expect(login.status()).toBe(200)
  const { access_token: token } = await login.json()
  await page.addInitScript(value => localStorage.setItem('access_token', value), token)

  const responsePromise = page.waitForResponse(response => response.url().endsWith('/api/v1/admin/dashboard/kpis'))
  await page.goto('/dashboard')
  const response = await responsePromise
  expect(response.status()).toBe(200)
  const data = await response.json()
  const percent = (rate: number) => `${rate.toLocaleString('vi-VN', { maximumFractionDigits: 2 })}%`
  const useful = data.total_packages > 0 ? percent(data.useful_assistance_rate) : '—'
  const escalation = data.total_packages > 0 || data.total_tickets > 0 ? percent(data.escalation_rate) : '—'
  await expect(value(page, usefulLabel)).toHaveText(useful)
  await expect(value(page, escalationLabel)).toHaveText(escalation)
  await page.getByRole('link', { name: 'Analytics', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Hiệu quả hỗ trợ AI' }).locator('.analytics-detail-list strong').first()).toHaveText(useful)
})
