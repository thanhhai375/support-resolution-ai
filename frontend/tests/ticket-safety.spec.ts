import { randomUUID } from 'node:crypto'
import { expect, test, type Page } from '@playwright/test'

const product = { id: randomUUID(), name: 'Thiết bị kiểm thử' }
const category = { id: randomUUID(), name: 'Danh mục kiểm thử' }
const reason = 'Ghi nhận khói tại tủ điều khiển'

function makeTicket(subject: string, status: string, priority: string, isHazardEscalated: boolean) {
  const id = randomUUID()
  return {
    id,
    ticket_number: `TK-${id.slice(0, 8)}`,
    subject,
    status,
    priority,
    product_id: product.id,
    is_hazard_escalated: isHazardEscalated,
    hazard_reason: isHazardEscalated ? reason : null,
    created_at: new Date().toISOString(),
  }
}

function safetyKpi(page: Page) {
  return page.locator('.dashboard-stats .stat-card').filter({ hasText: 'Cảnh báo khẩn cấp' })
    .locator('.stat-value > span:first-child')
}

async function expectDashboardSafety(page: Page, danger: number, pending: number) {
  const stats = page.getByRole('region', { name: 'Chỉ số tổng quan' })
  await expect(stats.locator('.stat-card').filter({ hasText: 'Cảnh báo an toàn / HOLD' }).locator('.stat-value')).toHaveText(`${danger} / 0`)
  await expect(stats.locator('.stat-card').filter({ hasText: 'Chờ duyệt & thẩm định' }).locator('.stat-value')).toHaveText(String(pending))
  const queue = page.getByRole('region', { name: 'Hàng đợi cần xử lý ưu tiên' })
  await queue.getByRole('button', { name: 'Nguy hiểm', exact: true }).click()
  await expect(queue.getByRole('link')).toHaveCount(danger)
}

test('the API safety flag stays independent of priority and workflow after creation, reload and update', async ({ page }) => {
  const email = 'tester@example.com'
  const claims = Buffer.from(JSON.stringify({ sub: email, exp: Math.floor(Date.now() / 1000) + 3600 })).toString('base64url')
  await page.addInitScript(token => localStorage.setItem('access_token', token), `e30.${claims}.test`)
  await page.route('**/api/auth/me', route => route.fulfill({ json: { id: 'tester', email, full_name: 'Tester', role: 'administrator' } }))
  await page.route('**/api/tickets/options', route => route.fulfill({ json: { products: [product], categories: [category] } }))
  let refreshes = 0
  await page.route('**/api/v1/dashboard/summary', route => {
    refreshes++
    const hazards = rows.filter(row => row.is_hazard_escalated && row.status !== 'RESOLVED')
    return route.fulfill({ json: {
      kpis: {
        open_tickets: rows.filter(row => row.status !== 'RESOLVED').length, pending_review_count: 1 + hazards.length,
        hazard_escalated_count: hazards.length, hold_count: 0, new_in_latest_batch: 0, expiring_within_24h_count: 0,
        useful_packages: 0, total_packages: 0, useful_assistance_rate: 0, escalation_rate: 0,
      },
      priority_queue: hazards.map(row => ({
        ticket_id: row.id, ticket_number: row.ticket_number, subject: row.subject, priority: row.priority,
        customer_name: null, product_code: null, control_status: 'HAZARD_ESCALATED', approval_expires_at: null,
      })),
        outcome_lifecycle: {
          draft: 0, approved: 0, exported: 0, action_reported: 0, action_verified: 0,
          awaiting_customer: 0, customer_confirmed_resolved: 0, administratively_closed: 0, reopened: 0,
        },
        operations_health: {
          last_batch_accepted: 0, last_batch_quarantined: 0, active_approved_passages: 0, passage_cap: 500,
          active_revocations: 0, p95_latency_ms: null, latest_batch_at: null, batch_freshness_ok: false, ai_generation_enabled: true,
        },
    } })
  })

  const rows = [
    {
      ...makeTicket('Ưu tiên khẩn cấp nhưng không cảnh báo', 'IN_PROGRESS', 'CRITICAL', false),
      safetyLabel: true,
      hazard_reason: 'Lý do cũ không còn hiệu lực',
    },
    makeTicket('Ticket thông thường', 'OPEN', 'MEDIUM', false),
    makeTicket('Ticket chuyển cấp từ dữ liệu cũ', 'ESCALATED', 'HIGH', false),
  ]

  await page.route('**/api/tickets?*', route => route.fulfill({ json: { items: rows } }))
  await page.route('**/api/tickets', async route => {
    const input = route.request().postDataJSON()
    expect(input).toMatchObject({ is_hazard_escalated: true, hazard_reason: reason, priority: 'CRITICAL' })
    expect(input).not.toHaveProperty('status')
    const created = makeTicket(input.subject, 'PENDING', 'CRITICAL', true)
    rows.unshift(created)
    await route.fulfill({ status: 201, json: { data: created } })
  })
  await page.route(/\/api\/tickets\/[\da-f-]+$/, async route => {
    const row = rows.find(item => item.id === new URL(route.request().url()).pathname.split('/').pop())!
    if (route.request().method() === 'PATCH') {
      expect(route.request().postDataJSON()).toEqual({ status: 'RESOLVED' })
      row.status = 'RESOLVED'
      return route.fulfill({ json: { data: row } })
    }
    return route.fulfill({ json: row })
  })
  await page.route('**/api/tickets/*/notes', route => route.fulfill({ json: [] }))
  await page.route('**/api/tickets/*/copilot/approval', route => route.fulfill({ status: 404, json: { detail: `No Copilot approval package found for ticket '${route.request().url().split('/').at(-3)}'` } }))
  await page.route('**/api/tickets?*category_id=*', route => route.fulfill({ json: { total: rows.length } }))

  await page.goto('/tickets')
  const row = (name: string) => page.getByRole('row', { name: new RegExp(name) })
  await expect(row('Ưu tiên khẩn cấp nhưng không cảnh báo').getByRole('cell', { name: 'Không', exact: true })).toBeVisible()
  await expect(row('Ticket thông thường').getByRole('cell', { name: 'Không', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Ưu tiên khẩn cấp nhưng không cảnh báo', exact: true }).click()
  await expect(page.locator('.ticket-properties')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Cảnh báo an toàn khẩn cấp' })).toHaveCount(0)
  await page.getByRole('link', { name: 'Ticket Feed' }).click()

  await page.getByRole('button', { name: 'Tạo ticket', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Tiêu đề ticket').fill('Ticket cảnh báo chờ duyệt')
  await dialog.getByLabel('Tên khách hàng').fill('Khách kiểm thử')
  await dialog.getByLabel('Mức độ ưu tiên').selectOption('URGENT')
  await dialog.getByLabel('Sản phẩm').selectOption(product.id)
  await dialog.getByLabel('Danh mục yêu cầu').selectOption(category.id)
  await dialog.getByLabel('Nhãn an toàn').selectOption('true')
  await dialog.getByLabel('Lý do cảnh báo an toàn').fill(reason)
  await dialog.getByRole('button', { name: 'Tạo ticket', exact: true }).click()
  await expect(dialog).not.toBeVisible()
  await expect.poll(() => refreshes).toBe(2)
  await expect(row('Ticket cảnh báo chờ duyệt')).toContainText('Chờ duyệt')
  await expect(row('Ticket cảnh báo chờ duyệt')).toContainText('Có cảnh báo')

  await page.getByRole('combobox', { name: 'Lọc trạng thái' }).selectOption('SAFETY_ALERT')
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(row('Ticket cảnh báo chờ duyệt')).toBeVisible()
  await page.getByRole('combobox', { name: 'Lọc trạng thái' }).selectOption('HAZARD_ESCALATED')
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(row('Ticket chuyển cấp từ dữ liệu cũ')).toBeVisible()

  await page.getByRole('link', { name: 'Live Dashboard' }).click()
  await expectDashboardSafety(page, 1, 2)
  await page.reload()
  await expectDashboardSafety(page, 1, 2)
  await page.getByRole('link', { name: 'Analytics', exact: true }).click()
  await expect(safetyKpi(page)).toHaveText('1')

  await page.getByRole('link', { name: 'Ticket Feed' }).click()
  await page.getByRole('button', { name: 'Ticket cảnh báo chờ duyệt', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Cảnh báo an toàn khẩn cấp' })).toContainText(reason)
  await page.getByRole('combobox', { name: 'Trạng thái', exact: true }).selectOption('RESOLVED')
  await expect(page.getByText('Đã lưu thay đổi ticket vào Backend.')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Cảnh báo an toàn khẩn cấp' })).toContainText(reason)
  await page.getByRole('link', { name: 'Live Dashboard' }).click()
  await expectDashboardSafety(page, 0, 1)
  expect(refreshes).toBe(4)
  await page.getByRole('link', { name: 'Analytics', exact: true }).click()
  await expect(safetyKpi(page)).toHaveText('1')
})
