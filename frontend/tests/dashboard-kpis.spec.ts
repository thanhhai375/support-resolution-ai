import { expect, test, type Page } from '@playwright/test'

const endpoint = '**/api/v1/dashboard/summary'
const usefulLabel = 'Tỷ lệ hỗ trợ hữu ích'
const { CRM79_LIVE_ADMIN_EMAIL: liveEmail, CRM79_LIVE_ADMIN_PASSWORD: livePassword } = process.env

// Live runs use a real access token, so keep it out of test traces.
test.use({ trace: liveEmail && livePassword ? 'off' : 'retain-on-failure' })

const budgetEndpoint = '**/api/v1/copilot/budget'
const budget = {
  year_month: '2026-12', package_count: 7, max_monthly_packages: 800,
  total_calls: 8, max_monthly_calls: 1600, estimated_cost_vnd: 0, max_monthly_cost_vnd: 800000,
}
function summary(data: typeof full) {
  return {
    kpis: {
      ...data, pending_review_count: data.open_tickets ? 4 : 0,
      expiring_within_24h_count: 0, hazard_escalated_count: 0, hold_count: 0, new_in_latest_batch: 0,
    },
    priority_queue: [],
    outcome_lifecycle: {
      draft: 0, approved: 0, exported: 0, action_reported: 0, action_verified: 0,
      awaiting_customer: 0, customer_confirmed_resolved: 0, administratively_closed: 0, reopened: 0,
    },
    operations_health: {
      last_batch_accepted: 0, last_batch_quarantined: 0, active_approved_passages: 0, passage_cap: 500,
      active_revocations: 0, p95_latency_ms: null, latest_batch_at: null, batch_freshness_ok: false, ai_generation_enabled: true,
    },
  }
}

const full = {
  useful_assistance_rate: 100, escalation_rate: 100,
  total_packages: 5, useful_packages: 5, open_tickets: 19,
}
const empty = {
  useful_assistance_rate: 0, escalation_rate: 0,
  total_packages: 0, useful_packages: 0, open_tickets: 0,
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
  await page.route(budgetEndpoint, route => route.fulfill({ json: budget }))
  await page.route('**/api/tickets/ticket-kpi', route => route.fulfill({ json: ticket }))
  await page.route('**/api/tickets/ticket-kpi/notes', route => route.fulfill({ json: [] }))
  await page.route('**/api/copilot/settings', route => route.fulfill({ json: {
    model_version: 'qa', max_input_tokens: 4096, max_output_tokens: 1024,
  } }))
  await page.route('**/api/v1/admin/ai-kill-switch', route => route.fulfill({ json: { enabled: true, reason: '' } }))
  return token
}

test('loads the useful rate and shares the result with Analytics under reduced motion', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const token = await mockWorkspace(page)
  let requests = 0
  let release!: () => void
  const pending = new Promise<void>(resolve => { release = resolve })
  await page.route(endpoint, async route => {
    requests++
    expect(route.request().headers().authorization).toBe(`Bearer ${token}`)
    await pending
    await route.fulfill({ json: summary(full) })
  })

  await page.goto('/dashboard')
  await expect(card(page, usefulLabel).locator('.stat-value--loading')).toBeVisible()
  release()
  await expect(value(page, usefulLabel)).toHaveText('100%')
  await expect(card(page, usefulLabel)).toContainText('Gói hữu ích · 5 / 5')
  await expect(card(page, usefulLabel).locator('.stat-value--counting')).toHaveCount(0)

  await page.getByRole('link', { name: 'Analytics', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Hiệu quả hỗ trợ AI' }).getByText('100%', { exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'Live Dashboard', exact: true }).click()
  await expect(value(page, usefulLabel)).toHaveText('100%')
  expect(requests).toBe(1)
})

for (const scenario of [
  { name: 'packages with zero rates', data: { ...empty, total_packages: 5, open_tickets: 19 }, useful: '0%', hint: 'Gói hữu ích · 0 / 5' },
  { name: 'only tickets', data: { ...empty, open_tickets: 19 }, useful: '0%', hint: 'Gói hữu ích · 0 / 0' },
  { name: 'no packages or tickets', data: empty, useful: '0%', hint: 'Gói hữu ích · 0 / 0' },
]) {
  test(`renders the correct denominators for ${scenario.name}`, async ({ page }) => {
    await mockWorkspace(page)
    await page.route(endpoint, route => route.fulfill({ json: summary(scenario.data) }))
    await page.goto('/dashboard')
    await expect(card(page, usefulLabel)).toContainText(scenario.hint)
    await expect(value(page, usefulLabel)).toHaveText(scenario.useful)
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
    await expect(card(page, usefulLabel)).toContainText('Gói hữu ích · — / —')
    await expect(value(page, usefulLabel)).toHaveText('—')
    await expect(value(page, 'Tổng ticket đang mở')).toHaveText('—')
    await page.getByRole('link', { name: 'Analytics', exact: true }).click()
    await expect(page.getByRole('region', { name: 'Hiệu quả hỗ trợ AI' })).toContainText(message)
    await expect(value(page, 'Tổng số ticket')).toHaveText('1')
  })
}

test('a manager can open both reports without requesting administrator KPIs', async ({ page }) => {
  await mockWorkspace(page, 'knowledge_steward')
  let requests = 0
  await page.route('**/api/v1/admin/dashboard/kpis', route => { requests++; return route.abort() })
  await page.route(endpoint, route => route.fulfill({ json: summary(full) }))
  await page.goto('/dashboard')
  await expect(value(page, usefulLabel)).toHaveText('100%')
  await expect(value(page, 'Chờ duyệt & thẩm định')).toHaveText('4')
  await page.getByRole('link', { name: 'Analytics', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Hiệu quả hỗ trợ AI' })).toContainText('100%')
  await expect(value(page, 'Chờ duyệt')).toHaveText('4')
  await page.getByRole('link', { name: 'Ticket Feed' }).click()
  await expect(page.locator('.workspace-metric').filter({ hasText: 'Chờ duyệt' }).locator('dd')).toHaveText('4')
  expect(requests).toBe(0)
})

test('reuses summary on navigation and refreshes after a late package save and F5', async ({ page }) => {
  await mockWorkspace(page)
  let data = full
  let requests = 0
  await page.route(endpoint, route => { requests++; return route.fulfill({ json: summary(data) }) })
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
  expect(requests).toBe(1)
  finishGeneration()
  await expect(value(page, usefulLabel)).toHaveText('83,33%')
  expect(requests).toBe(2)
  data = { ...data, useful_assistance_rate: 66.67, useful_packages: 4 }
  await page.reload()
  await expect(value(page, usefulLabel)).toHaveText('66,67%')
  expect(requests).toBe(3)
})

test('renders Dashboard and Analytics from the live administrator endpoint', async ({ page, request }) => {
  test.skip(!liveEmail || !livePassword, 'Set the local Administrator credentials to run the live API test.')

  const login = await request.post('/api/auth/login', { data: { email: liveEmail, password: livePassword } })
  expect(login.status()).toBe(200)
  const { access_token: token } = await login.json()
  await page.addInitScript(value => localStorage.setItem('access_token', value), token)

  const responsePromise = page.waitForResponse(response => response.url().endsWith('/api/v1/dashboard/summary'))
  await page.goto('/dashboard')
  const response = await responsePromise
  expect(response.status()).toBe(200)
  const { kpis: data } = await response.json()
  const percent = (rate: number) => `${rate.toLocaleString('vi-VN', { maximumFractionDigits: 2 })}%`
  const useful = percent(data.useful_assistance_rate)
  await expect(value(page, usefulLabel)).toHaveText(useful)
  await page.getByRole('link', { name: 'Analytics', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Hiệu quả hỗ trợ AI' }).locator('.analytics-detail-list strong').first()).toHaveText(useful)
})

for (const role of ['administrator', 'knowledge_steward']) {
  test(`${role} shares a single monthly budget across Dashboard and AI Settings`, async ({ page }) => {
    const token = await mockWorkspace(page, role)
    let calls = 0
    await page.route(endpoint, route => route.fulfill({ json: summary(full) }))
    await page.route(budgetEndpoint, route => {
      expect(route.request().headers().authorization).toBe(`Bearer ${token}`)
      calls++
      return route.fulfill({ json: budget })
    })
    await page.goto('/dashboard')
    for (const name of ['Hạn mức tháng', 'Hạn mức Copilot theo tháng']) {
      if (name !== 'Hạn mức tháng') await page.getByRole('link', { name: 'AI Settings' }).click()
      const region = page.getByRole('region', { name, exact: true })
      for (const amount of ['7 / 800', '8 / 1.600', '0 / 800.000']) await expect(region).toContainText(amount)
    }
    await expect(page.getByRole('heading', { name: /Kiểm tra an toàn|Phân loại yêu cầu/ })).toHaveCount(0)
    const generation = page.getByRole('switch', { name: 'Chức năng sinh AI' })
    await expect(generation).toBeChecked()
    if (role === 'knowledge_steward') await expect(generation).toBeDisabled()
    else await expect(generation).toBeEnabled()
    expect(calls).toBe(1)
  })
}

test('a malformed budget never falls back to summary counters', async ({ page }) => {
  await mockWorkspace(page)
  await page.route(endpoint, route => route.fulfill({ json: summary(full) }))
  await page.route(budgetEndpoint, route => route.fulfill({ json: { ...budget, estimated_cost_vnd: null } }))
  await page.goto('/dashboard')
  await expect(value(page, usefulLabel)).toHaveText('100%')
  const quota = page.getByRole('region', { name: 'Hạn mức tháng' })
  await expect(quota.getByRole('alert')).toContainText('Không tải được hạn mức')
  await expect(quota.locator('.dashboard-quota-row dd')).toHaveText([/— \/ —/, /— \/ —/, /— \/ —/])
})

test('legacy AI_SOLVED never appears as a business option or counts as resolved', async ({ page }) => {
  await mockWorkspace(page)
  await page.route(endpoint, route => route.fulfill({ json: summary(full) }))
  await page.route('**/api/tickets?*', route => route.fulfill({ json: { items: [
    { id: 'legacy', ticket_number: 'TK-LEGACY', subject: 'Legacy', status: 'AI_SOLVED' },
    { id: 'resolved', ticket_number: 'TK-RESOLVED', subject: 'Resolved ticket', status: 'RESOLVED' },
  ] } }))
  await page.goto('/tickets')
  await expect(page.getByRole('row', { name: /TK-LEGACY/ })).toContainText('Chưa xác minh')
  await expect(page.locator('option[value="AI_SOLVED"]')).toHaveCount(0)
  await expect(page.getByText(/AI[_ ]Solved/i)).toHaveCount(0)
  await page.getByRole('link', { name: 'Analytics', exact: true }).click()
  await expect(value(page, 'Tổng số ticket')).toHaveText('2')
  await expect(value(page, 'Đã giải quyết')).toHaveText('1')
  await expect(page.getByText(/AI[_ ]Solved/i)).toHaveCount(0)
})

test('each confirmed Kill-Switch change refreshes the summary and budget exactly once', async ({ page }) => {
  await mockWorkspace(page)
  let summaries = 0
  let budgets = 0
  let enabled = true
  await page.route(endpoint, route => {
    summaries++
    const data = summary(full)
    data.operations_health.ai_generation_enabled = enabled
    return route.fulfill({ json: data })
  })
  await page.route(budgetEndpoint, route => { budgets++; return route.fulfill({ json: budget }) })
  await page.route('**/api/v1/admin/ai-kill-switch', route => {
    if (route.request().method() === 'PATCH') {
      expect(route.request().postDataJSON()).toEqual({ enabled: !enabled, reason: enabled ? 'QA' : '' })
      enabled = !enabled
    }
    return route.fulfill({ json: { enabled, reason: '' } })
  })
  await page.goto('/ai-settings')
  const section = page.getByRole('region', { name: 'Kiểm soát khẩn cấp AI' })
  for (const turnOn of [false, true]) {
    await section.getByText('Chức năng sinh AI', { exact: true }).click()
    if (!turnOn) await section.getByLabel('Lý do tắt AI').fill('QA')
    await section.locator('form button.primary-button').click()
    await expect(section).toContainText(turnOn ? 'Đã bật chức năng sinh AI.' : 'Đã tắt chức năng sinh AI.')
    await expect.poll(() => [summaries, budgets]).toEqual(turnOn ? [3, 3] : [2, 2])
  }
  await page.getByRole('link', { name: 'Live Dashboard' }).click()
  await expect(page.locator('.dashboard-details div').filter({ hasText: 'Kill-Switch' }).locator('dd')).toHaveText('Tắt')
  expect([summaries, budgets]).toEqual([3, 3])
})
