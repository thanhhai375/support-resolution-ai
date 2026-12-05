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
    expect(input.category_id).toBe(category.id)
    const created = ticket(rows.length, input.subject, input.product_id, new Date().toISOString())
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
  await expect(deviceFilter.getByRole('option')).toHaveText(['Tất cả thiết bị', motors.name, drives.name])
  await deviceFilter.selectOption(drives.id)
  await expect(page.getByText('Không tìm thấy ticket phù hợp')).toBeVisible()
  await deviceFilter.selectOption('ALL')
  await search.fill('Thiếu thiết bị')
  await expect(findRow('Thiếu thiết bị')).toContainText('Chưa xác định')
  await expect(findRow('Thiếu thiết bị')).not.toContainText(category.name)
  await search.clear()

  await createTicket(page, 'Kiểm thử tạo Motors', motors.id)
  await expect(findRow('Kiểm thử tạo Motors').getByRole('cell', { name: motors.name, exact: true })).toBeVisible()
  await createTicket(page, 'Kiểm thử tạo Drives', drives.id)
  await expect(findRow('Kiểm thử tạo Drives').getByRole('cell', { name: drives.name, exact: true })).toBeVisible()
  expect(optionsRequests).toBe(1)

  await page.reload()
  await expect(findRow('Kiểm thử tạo Motors')).toContainText(motors.name)
  await expect(findRow('Kiểm thử tạo Drives')).toContainText(drives.name)
  await search.fill('Kiểm thử')
  await deviceFilter.selectOption(motors.id)
  await expect(page.getByText('Hiển thị 1–7 trên 9 ticket')).toBeVisible()
  await page.getByRole('button', { name: 'Trang sau' }).click()
  await expect(page.getByText('Hiển thị 8–9 trên 9 ticket')).toBeVisible()
  await deviceFilter.selectOption(drives.id)
  await expect(page.getByText('Hiển thị 1–1 trên 1 ticket')).toBeVisible()

  await page.getByRole('button', { name: 'Kiểm thử tạo Drives', exact: true }).click()
  const properties = page.locator('.ticket-properties')
  await expect(properties.getByText(drives.name, { exact: true })).toBeVisible()
  await properties.getByRole('combobox', { name: 'Mức ưu tiên' }).selectOption('HIGH')
  await expect(properties.getByText('Đã lưu thay đổi ticket vào Backend.')).toBeVisible()
  await expect(properties.getByText(drives.name, { exact: true })).toBeVisible()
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
  await expect(deviceFilter.getByRole('option')).toHaveText(['Tất cả thiết bị', motors.name, drives.name])
  await expect(page.getByRole('row', { name: /Thiết bị chờ tải/ })).toContainText(motors.name)
  expect(optionsRequests).toBe(2)
})
