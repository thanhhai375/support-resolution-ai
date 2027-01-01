import { randomUUID } from 'node:crypto'
import { expect, test, type Page } from '@playwright/test'

const motors = { id: randomUUID(), name: 'Động cơ (Motors)' }
const drives = { id: randomUUID(), name: 'Biến tần (Drives)' }
const category = { id: randomUUID(), name: 'Yêu cầu tài liệu' }
const options = { products: [motors, drives], categories: [category] }

async function signIn(page: Page) {
  const email = 'tester@example.com'
  const claims = Buffer.from(JSON.stringify({ sub: email, exp: Math.floor(Date.now() / 1000) + 3600 })).toString('base64url')
  await page.addInitScript(token => localStorage.setItem('access_token', token), `e30.${claims}.test`)
  await page.route('**/api/auth/me', route => route.fulfill({ json: { id: 'tester', email, full_name: 'Tester', role: 'support_agent' } }))
}

function ticket(number: number, subject: string, productId: string | null, createdAt = '2025-01-01T00:00:00Z') {
  return {
    id: randomUUID(),
    ticket_number: `TK-TEST-${number}`,
    subject,
    product_id: productId,
    category_id: category.id,
    category: category.name,
    status: 'OPEN',
    priority: 'MEDIUM',
    created_at: createdAt,
  }
}

async function createTicket(page: Page, title: string, productId: string) {
  await page.getByRole('button', { name: 'Tạo ticket', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Tiêu đề ticket').fill(title)
  await dialog.getByLabel('Tên khách hàng').fill('Khách kiểm thử')
  await dialog.getByLabel('Số sê-ri').fill('SN-151')
  await dialog.getByLabel('Phiên bản firmware').fill('v1.5.1')
  await dialog.getByLabel('Người nhận dự kiến').fill('QA Song Nhật')
  await dialog.getByLabel('Sản phẩm').selectOption(productId)
  await dialog.getByLabel('Danh mục yêu cầu').selectOption(category.id)
  await dialog.getByRole('button', { name: 'Tạo ticket', exact: true }).click()
  await expect(dialog).not.toBeVisible()
}

test('product options drive names and filters across creation, reload, pagination, and detail updates', async ({ page }) => {
  await signIn(page)
  let optionsRequests = 0
  const rows = Array.from({ length: 8 }, (_, index) => ticket(index, `Kiểm thử mẫu ${index}`, motors.id))
  rows.push(ticket(8, 'Thiếu thiết bị', null))
  await page.route('**/api/tickets/options', route => {
    optionsRequests += 1
    return route.fulfill({ json: options })
  })
  await page.route('**/api/tickets?*', route => route.fulfill({ json: { items: rows } }))
  await page.route('**/api/tickets', async route => {
    const input = route.request().postDataJSON()
    expect(input.product_id).toBe(input.subject.includes('Motors') ? motors.id : drives.id)
    expect(input).toMatchObject({ serial_number: 'SN-151', firmware_version: 'v1.5.1', intended_recipient: 'QA Song Nhật' })
    expect(input.category_id).toBe(category.id)
    const created = ticket(rows.length, input.subject, input.product_id, new Date().toISOString())
    Object.assign(created, { serial_number: input.serial_number, firmware_version: input.firmware_version, intended_recipient: input.intended_recipient })
    rows.unshift(created)
    await route.fulfill({ status: 201, json: { data: created } })
  })
  await page.route(/\/api\/tickets\/[\da-f-]+$/, async route => {
    const record = rows.find(row => row.id === new URL(route.request().url()).pathname.split('/').pop())!
    if (route.request().method() === 'PATCH') {
      expect(route.request().postDataJSON()).toEqual({ priority: 'HIGH' })
      record.priority = 'HIGH'
      await route.fulfill({ json: { data: record } })
      return
    }
    await route.fulfill({ json: record })
  })
  await page.route('**/api/tickets/*/notes', route => route.fulfill({ json: [] }))
  await page.route('**/api/tickets/*/copilot/approval', route => route.fulfill({ status: 404, json: { detail: `No Copilot approval package found for ticket '${route.request().url().split('/').at(-3)}'` } }))

  await page.goto('/tickets')
  const deviceFilter = page.getByRole('combobox', { name: 'Lọc thiết bị' })
  const findRow = (name: string) => page.getByRole('row', { name: new RegExp(name) })
  const search = page.getByRole('textbox', { name: 'Tìm kiếm ticket', exact: true })
  await expect(deviceFilter.getByRole('option')).toHaveText(['Tất cả thiết bị', 'Động cơ', 'Biến tần'])
  await deviceFilter.selectOption(drives.id)
  await expect(page.getByText('Không tìm thấy ticket phù hợp')).toBeVisible()
  await deviceFilter.selectOption('ALL')
  await search.fill('Thiếu thiết bị')
  await expect(findRow('Thiếu thiết bị')).toContainText('Chưa xác định')
  await expect(findRow('Thiếu thiết bị')).not.toContainText(category.name)
  await search.clear()

  await createTicket(page, 'Kiểm thử tạo Motors', motors.id)
  await expect(findRow('Kiểm thử tạo Motors').getByRole('cell', { name: 'Động cơ', exact: true })).toBeVisible()
  await createTicket(page, 'Kiểm thử tạo Drives', drives.id)
  await expect(findRow('Kiểm thử tạo Drives').getByRole('cell', { name: 'Biến tần', exact: true })).toBeVisible()
  expect(optionsRequests).toBe(1)

  await page.reload()
  await expect(findRow('Kiểm thử tạo Motors')).toContainText('Động cơ')
  await expect(findRow('Kiểm thử tạo Drives')).toContainText('Biến tần')
  await search.fill('Kiểm thử')
  await deviceFilter.selectOption(motors.id)
  await expect(page.getByText('Hiển thị 1–7 trên 9 ticket')).toBeVisible()
  await page.getByRole('button', { name: 'Trang sau' }).click()
  await expect(page.getByText('Hiển thị 8–9 trên 9 ticket')).toBeVisible()
  await deviceFilter.selectOption(drives.id)
  await expect(page.getByText('Hiển thị 1–1 trên 1 ticket')).toBeVisible()

  await page.getByRole('button', { name: 'Kiểm thử tạo Drives', exact: true }).click()
  const properties = page.locator('.ticket-properties')
  for (const field of ['SN-151', 'v1.5.1', 'QA Song Nhật']) {
    await expect(properties.getByText(field, { exact: true })).toBeVisible()
  }
  await expect(properties.getByText('Biến tần', { exact: true })).toBeVisible()
  await properties.getByRole('combobox', { name: 'Mức ưu tiên' }).selectOption('HIGH')
  await expect(properties.getByText('Đã lưu thay đổi ticket vào Backend.')).toBeVisible()
  await expect(properties.getByText('Biến tần', { exact: true })).toBeVisible()
  expect(optionsRequests).toBe(2)
})

test('device options can retry without hiding tickets or inventing a device group', async ({ page }) => {
  await signIn(page)
  let optionsRequests = 0
  let failFirstRequest = () => {}
  const pending = new Promise<void>(resolve => { failFirstRequest = resolve })
  await page.route('**/api/tickets/options', async route => {
    optionsRequests += 1
    if (optionsRequests === 1) {
      await pending
      return route.fulfill({ status: 503 })
    }
    return route.fulfill({ json: options })
  })
  await page.route('**/api/tickets?*', route => route.fulfill({ json: { items: [ticket(1, 'Thiết bị chờ tải', motors.id)] } }))
  await page.goto('/tickets')
  const deviceFilter = page.getByRole('combobox', { name: 'Lọc thiết bị' })
  await expect(deviceFilter).toContainText('Đang tải thiết bị…')
  await expect(page.getByRole('row', { name: /Thiết bị chờ tải/ })).toContainText('Đang tải tên thiết bị…')
  failFirstRequest()
  await expect(page.getByRole('alert')).toContainText('Không tải được danh sách thiết bị')
  await expect(page.getByRole('row', { name: /Thiết bị chờ tải/ })).toContainText('Chưa tải được tên thiết bị')
  await expect(deviceFilter).toBeDisabled()

  await page.getByRole('button', { name: 'Thử lại' }).click()
  await expect(deviceFilter.getByRole('option')).toHaveText(['Tất cả thiết bị', 'Động cơ', 'Biến tần'])
  await expect(page.getByRole('row', { name: /Thiết bị chờ tải/ })).toContainText('Động cơ')
  expect(optionsRequests).toBe(2)
})

for (const listed of [false, true]) {
  test(`UUID deep-link loads detail for a ticket ${listed ? 'in' : 'outside'} the list`, async ({ page }) => {
    await signIn(page)
    const row = ticket(151, 'Ticket UUID', drives.id)
    let requests = 0
    let release!: () => void
    const pending = new Promise<void>(resolve => { release = resolve })
    await page.route('**/api/tickets/options', route => route.fulfill({ json: options }))
    await page.route('**/api/tickets?*', route => route.fulfill({ json: { items: listed ? [row] : [] } }))
    await page.route('**/api/tickets/' + row.id, async route => {
      requests++
      expect(route.request().method()).toBe('GET')
      await pending
      await route.fulfill({ json: {
        ...row, serial_number: 'SN-UUID-151', firmware_version: null, intended_recipient: 'QA UUID',
        product: { model: listed ? null : 'QA-DR-151' },
      } })
    })
    await page.route('**/api/tickets/*/notes', route => route.fulfill({ json: [] }))
    await page.goto('/tickets/' + row.id)
    await expect.poll(() => requests).toBe(1)
    await expect(page.getByText('Đang tải chi tiết ticket')).toBeAttached()
    release()
    await expect(page.getByRole('heading', { name: row.subject })).toBeVisible()
    const field = (label: string) => page.locator('.ticket-properties dt').filter({ hasText: label }).locator('+ dd')
    await expect(field('Model')).toHaveText(listed ? 'Chưa cung cấp' : 'QA-DR-151')
    await expect(field('Số sê-ri')).toHaveText('SN-UUID-151')
    await expect(field('Phiên bản firmware')).toHaveText('Chưa cung cấp')
    await expect(field('Người nhận dự kiến')).toHaveText('QA UUID')
    expect(requests).toBe(1)
  })
}

for (const status of [404, 503]) {
  test(`UUID fallback distinguishes HTTP ${status} without showing an unrelated ticket`, async ({ page }) => {
    await signIn(page)
    const uuid = randomUUID()
    await page.route('**/api/tickets?*', route => route.fulfill({ json: { items: [ticket(1, 'Other ticket', null)] } }))
    await page.route('**/api/tickets/options', route => route.fulfill({ json: options }))
    await page.route('**/api/tickets/' + uuid, route => route.fulfill({ status }))
    await page.goto('/tickets/' + uuid)
    await expect(page.getByText(status === 404 ? 'Không tìm thấy ticket' : 'Không thể tải chi tiết ticket.', { exact: true })).toBeVisible()
    await expect(page.locator('.ticket-properties')).toHaveCount(0)
  })
}
