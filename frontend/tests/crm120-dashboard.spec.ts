import { expect, test, type Page } from '@playwright/test'

const summaryEndpoint = '**/api/v1/dashboard/summary'
const heading = 'Chào mừng đến với Song Nhật'
const dashboardTickets = [
  { id: 'pending-id', ticket_number: 'TK-PENDING', subject: 'Yêu cầu thẩm định', status: 'PENDING_REVIEW', priority: 'HIGH', created_at: '2026-12-11T17:15:00Z' },
  { id: 'danger-id', ticket_number: 'TK-DANGER', subject: 'Động cơ quá nhiệt', status: 'PENDING_REVIEW', priority: 'URGENT', is_hazard_escalated: true, created_at: '2026-12-11T16:00:00Z' },
  { id: 'processing-id', ticket_number: 'TK-PROCESSING', subject: 'Kiểm tra thông số', status: 'PROCESSING', priority: 'LOW', created_at: '2026-12-09T05:00:00Z' },
  { id: 'resolved-id', ticket_number: 'TK-RESOLVED', subject: 'Ticket hoàn tất', status: 'RESOLVED', priority: 'MEDIUM', created_at: '2026-12-07T04:00:00Z' },
]
type DashboardTicketFixture = Omit<(typeof dashboardTickets)[number], 'created_at'> & { created_at: string | null }

const kpi = (page: Page, name: string) => page.locator('.dashboard-stats .stat-card').filter({ hasText: name }).locator('.stat-value')
const batch = (page: Page) => page.locator('.topbar').getByRole('status').locator('span').first()
const queue = (page: Page) => page.getByRole('region', { name: 'Hàng đợi cần xử lý ưu tiên' })

function summary(tickets: DashboardTicketFixture[]) {
  const active = tickets.filter(ticket => ticket.status !== 'RESOLVED')
  return {
    kpis: {
      open_tickets: active.length, pending_review_count: active.filter(ticket => ticket.status === 'PENDING_REVIEW').length,
      hazard_escalated_count: active.filter(ticket => ticket.is_hazard_escalated).length, hold_count: 0,
      new_in_latest_batch: 0, expiring_within_24h_count: 0, useful_packages: 0, total_packages: 0,
      useful_assistance_rate: 0, escalation_rate: 0,
    },
    priority_queue: active.map(ticket => ({
      ticket_id: ticket.id, ticket_number: ticket.ticket_number, subject: ticket.subject, priority: ticket.priority,
      customer_name: null, product_code: null, control_status: ticket.is_hazard_escalated ? 'HAZARD_ESCALATED'
        : ticket.status === 'PROCESSING' ? 'EXPIRING_SOON' : 'PENDING_REVIEW',
      approval_expires_at: ticket.status === 'PROCESSING' ? '2026-12-12T05:00:00Z' : null,
    })),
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

async function workspace(page: Page, role = 'ADMIN', tickets: DashboardTicketFixture[] | null = dashboardTickets) {
  await page.clock.setFixedTime(new Date('2026-12-12T03:00:00Z'))
  const claims = Buffer.from(JSON.stringify({ sub: 'crm120@example.test', exp: Date.parse('2026-12-13T03:00:00Z') / 1000 })).toString('base64url')
  const token = `e30.${claims}.test`
  await page.addInitScript(value => localStorage.setItem('access_token', value), token)
  await page.route('**/api/auth/me', route => route.fulfill({ json: { id: 'user', full_name: 'Nguyễn Thanh Tùng', email: 'crm120@example.test', role } }))
  await page.route('**/api/tickets?*', route => tickets
    ? route.fulfill({ json: { items: tickets } })
    : route.fulfill({ status: 503 }))
  await page.route('**/api/tickets/options', route => route.fulfill({ json: { products: [], categories: [] } }))
  await page.route('**/api/tickets/danger-id', route => route.fulfill({ json: dashboardTickets[1] }))
  await page.route('**/api/tickets/danger-id/notes', route => route.fulfill({ json: [] }))
  await page.route('**/api/tickets/danger-id/copilot/approval', route => route.fulfill({ status: 404, json: { detail: "No Copilot approval package found for ticket 'danger-id'" } }))
  await page.route('**/api/v1/copilot/budget', route => route.fulfill({ json: {
    year_month: '2026-12', package_count: 7, max_monthly_packages: 800,
    total_calls: 8, max_monthly_calls: 1600, estimated_cost_vnd: 0, max_monthly_cost_vnd: 800000,
  } }))
  return token
}

test('shares one authenticated Summary request across Dashboard and shell, including loading and empty', async ({ page }) => {
  const token = await workspace(page)
  let requests = 0
  let release!: () => void
  const pending = new Promise<void>(resolve => { release = resolve })
  await page.route(summaryEndpoint, async route => {
    requests++
    expect(route.request().headers().authorization).toBe(`Bearer ${token}`)
    await pending
    await route.fulfill({ json: {} })
  })
  await page.goto('/dashboard')
  await expect(batch(page)).toHaveText('Đang tải dữ liệu Batch…')
  await expect(page.getByRole('region', { name: 'Batch & Tri thức' })).toContainText('Đang tải dữ liệu Batch…')
  release()
  await expect(batch(page)).toHaveText('Chưa có dữ liệu Batch')
  await expect(page.getByRole('region', { name: 'Batch & Tri thức' })).toContainText('Chưa có dữ liệu Batch')
  await page.getByRole('link', { name: 'Ticket Feed' }).click()
  await expect(batch(page)).toHaveText('Chưa có dữ liệu Batch')
  await page.getByRole('link', { name: 'Live Dashboard' }).click()
  expect(requests).toBe(1)
})

for (const [status, message] of [
  [401, 'Phiên đăng nhập hết hiệu lực'],
  [403, 'Bạn không có quyền xem dữ liệu Batch'],
  [404, 'Chưa có dữ liệu Batch'],
  [503, 'Không tải được dữ liệu Batch'],
] as const) {
  test(`handles Summary HTTP ${status} while preserving independent ticket data`, async ({ page }) => {
    await workspace(page)
    await page.route(summaryEndpoint, route => route.fulfill({ status }))
    await page.goto('/dashboard')
    await expect(batch(page)).toHaveText(message)
    if (status === 401) {
      await expect(page.getByRole('region', { name: 'Batch & Tri thức' })).toContainText('Vui lòng đăng nhập lại.')
    }
    await expect(kpi(page, 'Tổng ticket đang mở')).toHaveText('—')
    await expect(page.getByRole('button', { name: '12/12 · 1 ticket' })).toBeVisible()
  })
}

test('retries network errors and does not assume an unpublished response format', async ({ page }) => {
  await workspace(page)
  let requests = 0
  await page.route(summaryEndpoint, route => ++requests === 1
    ? route.abort('failed')
    : route.fulfill({ json: { example: 'unexpected' } }))
  await page.goto('/dashboard')
  await expect(batch(page)).toHaveText('Không tải được dữ liệu Batch')
  await page.getByRole('button', { name: 'Thử tải lại' }).click()
  await expect(batch(page)).toHaveText('Chưa hỗ trợ định dạng dữ liệu Batch')
  expect(requests).toBe(2)
})

test('keeps global ticket search and account sign-out available', async ({ page }) => {
  const token = await workspace(page)
  await page.route(summaryEndpoint, route => route.fulfill({ status: 404 }))
  let revoked = false
  await page.route('**/api/auth/revoke', route => {
    expect(route.request().method()).toBe('DELETE')
    expect(route.request().headers().authorization).toBe(`Bearer ${token}`)
    revoked = true
    return route.fulfill({ status: 204 })
  })
  await page.goto('/dashboard')
  await page.getByRole('textbox', { name: 'Tìm kiếm ticket toàn hệ thống' }).fill('TK-DANGER')
  await page.getByRole('button', { name: /Động cơ quá nhiệt.*TK-DANGER/ }).click()
  await expect(page).toHaveURL('/tickets?search=TK-DANGER')
  await expect(page.getByRole('button', { name: 'TK-DANGER', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Đăng xuất' }).click()
  await expect(page).toHaveURL('/login')
  await expect.poll(() => revoked).toBe(true)
  expect(await page.evaluate(() => localStorage.getItem('access_token'))).toBeNull()
})

test('filters the priority queue, opens TicketDetail and the two quick actions', async ({ page }) => {
  await workspace(page)
  await page.route(summaryEndpoint, route => route.fulfill({ json: summary([dashboardTickets[1], dashboardTickets[0], dashboardTickets[2]]) }))
  await page.goto('/dashboard')
  await expect(queue(page).getByRole('link')).toHaveText(['TK-DANGER', 'TK-PENDING', 'TK-PROCESSING'])
  const urgentRow = queue(page).getByRole('row').filter({ hasText: 'TK-DANGER' })
  await expect(urgentRow.getByText('Khẩn cấp')).toHaveCSS('background-color', 'rgb(255, 240, 241)')
  await expect(queue(page).getByRole('row').filter({ hasText: 'TK-PROCESSING' }).locator('time')).toHaveAttribute('datetime', '2026-12-12T05:00:00Z')
  await queue(page).getByRole('button', { name: 'HOLD', exact: true }).click()
  await expect(queue(page)).toContainText('Không có ticket phù hợp.')
  await queue(page).getByRole('button', { name: 'Chờ duyệt', exact: true }).click()
  await expect(queue(page).getByRole('link')).toHaveText(['TK-PENDING'])
  await queue(page).getByRole('button', { name: 'Nguy hiểm', exact: true }).click()
  await expect(queue(page).getByRole('link')).toHaveText(['TK-DANGER'])
  await queue(page).getByRole('button', { name: 'Tất cả', exact: true }).click()
  await expect(queue(page).getByRole('link')).toHaveCount(3)
  await queue(page).getByRole('link', { name: 'TK-DANGER' }).click()
  await expect(page).toHaveURL('/tickets/TK-DANGER')
  await expect(page.getByRole('heading', { name: 'Động cơ quá nhiệt' })).toBeVisible()
  await page.getByRole('link', { name: 'Live Dashboard' }).click()
  await page.getByRole('link', { name: 'Mở hàng đợi chờ duyệt' }).click()
  await expect(page).toHaveURL('/tickets?status=PENDING_REVIEW')
  await expect(page.getByLabel('Lọc trạng thái')).toHaveValue('PENDING_REVIEW')
  await expect(page.getByRole('button', { name: 'TK-PROCESSING', exact: true })).toHaveCount(0)
  await page.getByRole('link', { name: 'Live Dashboard' }).click()
  await page.getByRole('link', { name: 'Danh sách ticket', exact: true }).click()
  await expect(page).toHaveURL('/tickets')
  await expect(page.getByLabel('Lọc trạng thái')).toHaveValue('ALL')
})

test('distinguishes actual zeros, missing metrics, and eight Vietnam calendar days', async ({ page }) => {
  await workspace(page, 'ADMIN', [])
  await page.route(summaryEndpoint, route => route.fulfill({ json: summary([]) }))
  await page.goto('/dashboard')
  await expect(page.locator('.dashboard-stats .stat-card')).toHaveCount(4)
  await expect(kpi(page, 'Tổng ticket đang mở')).toHaveText('0')
  await expect(kpi(page, 'Chờ duyệt & thẩm định')).toHaveText('0')
  await expect(kpi(page, 'Tỷ lệ hỗ trợ hữu ích')).toHaveText('0%')
  await expect(kpi(page, 'Cảnh báo an toàn / HOLD')).toHaveText('0 / 0')
  await expect(queue(page)).toContainText('Không có ticket phù hợp.')
  await expect(page.getByRole('group', { name: 'Số ticket trong 8 ngày gần nhất' }).getByRole('button')).toHaveCount(8)
  await expect(page.getByRole('button', { name: '12/12 · 0 ticket' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Phân tách kết quả xử lý (REV 05)' }).locator('.dashboard-outcome-ring')).toHaveText('0')
})

test('missing receipt dates do not become newly received tickets or zero wait times', async ({ page }) => {
  const withoutReceipt = { ...dashboardTickets[0], created_at: null, updated_at: '2026-12-12T02:00:00Z' }
  await workspace(page, 'ADMIN', [withoutReceipt])
  await page.route(summaryEndpoint, route => route.fulfill({ json: summary([withoutReceipt]) }))
  await page.goto('/dashboard')
  await expect(kpi(page, 'Tổng ticket đang mở')).toHaveText('1')
  await expect(queue(page).getByRole('row').filter({ hasText: 'TK-PENDING' }).getByRole('cell').last()).toHaveText('—')
  await expect(page.getByText('Chưa có ngày tiếp nhận', { exact: true })).toBeVisible()
  await expect(page.getByRole('group', { name: 'Số ticket trong 8 ngày gần nhất' })).toHaveCount(0)
})

test('keeps unavailable ticket metrics distinct from zero', async ({ page }) => {
  await workspace(page, 'STAFF', null)
  await page.route(summaryEndpoint, route => route.fulfill({ status: 404 }))
  await page.goto('/dashboard')
  await expect(queue(page)).toContainText('Chưa tải được dữ liệu hàng đợi từ máy chủ.')
  await expect(kpi(page, 'Tổng ticket đang mở')).toHaveText('—')
  await expect(page.getByRole('button', { name: /· 0 ticket/ })).toHaveCount(0)
})

for (const role of ['STAFF', 'ENGINEER', 'MANAGER', 'ADMIN']) {
  test(`preserves shell permissions for ${role}`, async ({ page }) => {
    await workspace(page, role)
    await page.route(summaryEndpoint, route => route.fulfill({ status: 404 }))
    await page.goto('/dashboard')
    const nav = page.getByRole('navigation')
    const privileged = role === 'MANAGER' || role === 'ADMIN'
    for (const name of ['Live Dashboard', 'Ticket Feed', 'Knowledge Base']) {
      await expect(nav.getByRole('link', { name, exact: true })).toBeVisible()
    }
    await expect(nav.getByRole('link', { name: 'Analytics' })).toHaveCount(privileged ? 1 : 0)
    await expect(nav.getByRole('link', { name: 'AI Settings' })).toHaveCount(privileged ? 1 : 0)
    await expect(nav.getByRole('link', { name: 'User Management' })).toHaveCount(role === 'ADMIN' ? 1 : 0)
    await expect(nav.getByText('Nạp dữ liệu CSV')).toHaveCount(privileged ? 1 : 0)
    await expect(nav.getByRole('link', { name: 'Nạp dữ liệu CSV' })).toHaveCount(privileged ? 1 : 0)
    await expect(page.locator('.sidebar-account')).toContainText('Nguyễn Thanh Tùng')
    if (!privileged) {
      await page.goto('/ai-settings')
      await expect(page).toHaveURL('/dashboard')
      await expect(page.getByText('Không có quyền truy cập trang này.')).toBeVisible()
    }
  })
}

for (const width of [390, 768, 1280, 1440, 1920]) {
  test(`renders usable layout at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 950 })
    await workspace(page)
    await page.route(summaryEndpoint, route => route.fulfill({ status: 404 }))
    await page.goto('/dashboard')
    await expect(page.getByRole('heading', { name: heading })).toBeVisible()
    await expect(page.getByRole('img', { name: 'Trụ sở Công ty TNHH TMDV Song Nhật' })).toBeVisible()
    await expect(page.getByRole('button', { name: '12/12 · 1 ticket' })).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    const table = page.getByRole('region', { name: 'Bảng hàng đợi ưu tiên' })
    if (width === 390) {
      expect(await table.evaluate(element => element.scrollWidth)).toBeGreaterThan(await table.evaluate(element => element.clientWidth))
      await page.getByRole('button', { name: 'Mở menu điều hướng' }).click()
      await expect(page.getByRole('dialog', { name: 'Workspace' }).getByRole('button', { name: 'Đăng xuất' })).toBeVisible()
      await page.keyboard.press('Escape')
      await expect(page.getByRole('button', { name: 'Mở menu điều hướng' })).toBeFocused()
    }
    await page.screenshot({ path: testInfo.outputPath('dashboard.png'), fullPage: true })
  })
}

test.describe('CSV reconciliation independent of the browser time zone', () => {
  test.use({ timezoneId: 'UTC' })

  for (const language of ['vi', 'en']) {
    test(`normalizes the multipart file name and shows finished_at in UTC+7 (${language})`, async ({ page }) => {
      await workspace(page)
      await page.addInitScript(language => localStorage.setItem('songnhat.preferences.v1', JSON.stringify({ language })), language)
      let summaries = 0
      let uploads = 0
      const finished = '2026-12-11T18:02:03Z'
      const file = 'customer_product_links.csv'
      const csv = [
        'link_id,account_key,product_code,serial_number,link_status,confidence_score,link_source,confirmed_by,confirmed_at,conflict_note,batch_id,record_version,owner,access_label,permitted_audience',
        'LNK-151,ACC-151,MOTORS,SN-151,approved,1.0,crm_registration,knowledge_steward,2026-12-10T09:00:00+07:00,,B-151,1,knowledge_steward,INTERNAL,knowledge_steward',
      ].join('\n')
      await page.route(summaryEndpoint, route => {
        summaries++
        return route.fulfill({ json: summary(dashboardTickets) })
      })
      await page.route('**/api/v1/ingestion/stats?*', route => route.fulfill({ json: { total_quarantined: 0, by_reason: {} } }))
      await page.route('**/api/v1/ingestion/quarantine?*', route => route.fulfill({ json: [] }))
      await page.route('**/api/v1/ingestion/upload', async route => {
        uploads++
        const req = route.request()
        expect(req.method()).toBe('POST')
        const body = await new Response(req.postDataBuffer()?.toString('utf8'), { headers: { 'Content-Type': req.headers()['content-type'] } }).formData()
        const uploaded = body.get('file') as File
        expect(uploaded.name).toBe(file)
        expect(await uploaded.text()).toBe(csv)
        expect(body.get('import_type')).toBe('increment')
        expect(body.get('batch_id')).toBe('B-151')
        await route.fulfill({ json: {
          batch_id: 'B-151', source_file: file, import_type: 'increment', total_rows: 1, accepted: 1,
          inserted_rows: 1, quarantined: 0, quarantined_rows: 0, db_available: true, reconciliation_ok: true,
          finished_at: finished, message: 'OK',
        } })
      })
      await page.goto('/ingestion')
      const choose = (name: string) => page.locator('#ingestion-file').setInputFiles({ name, mimeType: 'text/csv', buffer: Buffer.from(csv) })
      const submit = page.getByRole('button', { name: language === 'vi' ? 'Nạp CSV' : 'Import CSV', exact: true })
      await choose('unsupported (1).csv')
      await submit.click()
      await expect(page.getByRole('alert').filter({ hasText: /CSV/ })).toBeVisible()
      expect(uploads).toBe(0)
      expect(summaries).toBe(1)
      await choose('customer_product_links (1).csv')
      await page.locator('form:has(#ingestion-file) input[name="batch_id"]').fill('B-151')
      await submit.click()
      const time = new Intl.DateTimeFormat(language === 'vi' ? 'vi-VN' : 'en-GB', {
        dateStyle: 'short', timeStyle: 'medium', timeZone: 'Asia/Ho_Chi_Minh',
      }).format(new Date(finished))
      const label = language === 'vi' ? 'Thời điểm hoàn tất' : 'Completed at'
      await expect(page.getByText(`${label} (UTC+7) · ${time}`, { exact: true })).toBeVisible()
      await expect.poll(() => [uploads, summaries]).toEqual([1, 2])
    })
  }
})
