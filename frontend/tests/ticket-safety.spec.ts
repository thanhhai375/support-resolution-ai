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

async function expectProgress(page: Page, pending: number, resolved: number) {
  const stats = page.getByRole('region', { name: 'Tiến độ xử lý' })
  const expected = [['Chờ duyệt', pending], ['Đã giải quyết', resolved], ['Đã chuyển cấp', 1]] as const
  for (const [name, count] of expected) {
    const metrics = stats.locator('.status-progress-card').filter({ hasText: name }).locator('.status-progress-metrics')
    await expect(metrics.locator('b')).toHaveText(String(count))
    await expect(metrics.locator('span')).toHaveText(`${count * 25}%`)
  }
  await expect(stats.getByText('Trạng thái khác')).toContainText('1 ticket')
}

test('the API safety flag stays independent of priority and workflow after creation, reload and update', async ({ page }) => {
  const email = 'tester@example.com'
  const claims = Buffer.from(JSON.stringify({ sub: email, exp: Math.floor(Date.now() / 1000) + 3600 })).toString('base64url')
  await page.addInitScript(token => localStorage.setItem('access_token', token), `e30.${claims}.test`)
  await page.route('**/api/auth/me', route => route.fulfill({ json: { id: 'tester', email, full_name: 'Tester', role: 'administrator' } }))
  await page.route('**/api/tickets/options', route => route.fulfill({ json: { products: [product], categories: [category] } }))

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
    const created = makeTicket(input.subject, 'OPEN', 'CRITICAL', true)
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
  await expect(row('Ticket cảnh báo chờ duyệt')).toContainText('Chờ duyệt')
  await expect(row('Ticket cảnh báo chờ duyệt')).toContainText('Có cảnh báo')

  await page.getByRole('combobox', { name: 'Lọc trạng thái' }).selectOption('SAFETY_ALERT')
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(row('Ticket cảnh báo chờ duyệt')).toBeVisible()
  await page.getByRole('combobox', { name: 'Lọc trạng thái' }).selectOption('HAZARD_ESCALATED')
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(row('Ticket chuyển cấp từ dữ liệu cũ')).toBeVisible()

  await page.getByRole('link', { name: 'Live Dashboard' }).click()
  await expect(safetyKpi(page)).toHaveText('1')
  await expectProgress(page, 2, 0)
  await expect(page.locator('.rfp-kpi-grid .stat-card').filter({ hasText: 'Tỷ lệ cảnh báo an toàn' })).toContainText('25.0%')
  await page.reload()
  await expect(safetyKpi(page)).toHaveText('1')
  await expectProgress(page, 2, 0)
  await page.getByRole('link', { name: 'Analytics', exact: true }).click()
  await expect(safetyKpi(page)).toHaveText('1')

  await page.getByRole('link', { name: 'Ticket Feed' }).click()
  await page.getByRole('button', { name: 'Ticket cảnh báo chờ duyệt', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Cảnh báo an toàn khẩn cấp' })).toContainText(reason)
  await page.getByRole('combobox', { name: 'Trạng thái', exact: true }).selectOption('RESOLVED')
  await expect(page.getByText('Đã lưu thay đổi ticket vào Backend.')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Cảnh báo an toàn khẩn cấp' })).toContainText(reason)
  await page.getByRole('link', { name: 'Live Dashboard' }).click()
  await expect(safetyKpi(page)).toHaveText('1')
  await expectProgress(page, 1, 1)
  await page.getByRole('link', { name: 'Analytics', exact: true }).click()
  await expect(safetyKpi(page)).toHaveText('1')
})
