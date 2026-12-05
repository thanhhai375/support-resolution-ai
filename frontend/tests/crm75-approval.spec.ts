import { expect, test, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'

const endpoint = '**/api/tickets/ticket-75/copilot'
const missing = { status: 404, json: { detail: "No Copilot approval package found for ticket 'ticket-75'" } }
const pending = { intent: 'DOCUMENT_REQUEST', draft: 'Bản nháp ban đầu', citations: [], status: 'COMPLETED', approval_status: 'PENDING', rejection_reason: null }
const panel = (page: Page) => page.locator('.crm30-review')
const editor = (page: Page) => panel(page).getByLabel('Nội dung phản hồi khách hàng')
const generateButton = (page: Page) => panel(page).getByRole('button', { name: 'Tạo bản nháp', exact: true })

async function session(page: Page, role = 'ENGINEER') {
  const email = 'crm75@example.test'
  const token = `e30.${Buffer.from(JSON.stringify({ sub: email, exp: Math.floor(Date.now() / 1000) + 3600 })).toString('base64url')}.test`
  const ticket = { id: 'ticket-75', ticket_number: 'TK-75', subject: 'Ticket CRM-75', status: 'PENDING_REVIEW', product_id: 'product-1' }
  await page.addInitScript(value => localStorage.setItem('access_token', value), token)
  await page.route('**/api/auth/me', route => route.fulfill({ json: { id: 'user-75', email, full_name: 'CRM-75', role } }))
  await page.route('**/api/tickets?*', route => route.fulfill({ json: [ticket] }))
  await page.route('**/api/tickets/options', route => route.fulfill({ json: { products: [], categories: [] } }))
  await page.route('**/api/tickets/ticket-75', route => route.fulfill({ json: ticket }))
  await page.route('**/api/tickets/ticket-75/notes', route => route.fulfill({ json: [] }))
  await page.route('**/api/v1/admin/dashboard/kpis', route => route.fulfill({ json: { useful_assistance_rate: 0, escalation_rate: 0, total_packages: 0, useful_packages: 0, escalated_packages: 0, total_tickets: 1 } }))
  return token
}

test('only generates after a confirmed missing package and reloads persisted approval', async ({ page }) => {
  const token = await session(page)
  let saved = false
  let posts = 0
  const calls: string[] = []
  await page.route(`${endpoint}/approval`, route => {
    calls.push('GET')
    expect(route.request().method()).toBe('GET')
    expect(route.request().headers().authorization).toBe(`Bearer ${token}`)
    return route.fulfill(saved ? { json: pending } : missing)
  })
  await page.route(`${endpoint}/generate`, route => {
    calls.push('POST')
    posts++
    expect(route.request().method()).toBe('POST')
    expect(route.request().postDataJSON()).toMatchObject({ ticket_id: 'ticket-75', product_id: 'product-1', limit: 3 })
    saved = true
    return route.fulfill({ json: { intent: pending.intent, draft: 'Nội dung POST không phải approval state', citations: [] } })
  })
  await page.goto('/tickets/TK-75')
  await expect(generateButton(page)).toBeVisible()
  expect(posts).toBe(0)
  await generateButton(page).click()
  await expect(editor(page)).toHaveValue(pending.draft)
  expect(calls.slice(-3)).toEqual(['GET', 'POST', 'GET'])
  expect(posts).toBe(1)
  await page.reload()
  await expect(editor(page)).toHaveValue(pending.draft)
  await expect(generateButton(page)).toHaveCount(0)
  expect(posts).toBe(1)
})

test('does not generate when another session has saved a package before the click', async ({ page }) => {
  await session(page)
  let saved = false
  let posts = 0
  await page.route(`${endpoint}/approval`, route => route.fulfill(saved ? { json: pending } : missing))
  await page.route(`${endpoint}/generate`, route => { posts++; return route.abort() })
  await page.goto('/tickets/TK-75')
  await expect(generateButton(page)).toBeVisible()
  saved = true
  await generateButton(page).click()
  await expect(editor(page)).toHaveValue(pending.draft)
  expect(posts).toBe(0)
})

for (const status of [401, 403, 404, 500]) {
  test(`HTTP ${status} without the missing-package contract never enables generation`, async ({ page }) => {
    await session(page)
    let failed = true
    let posts = 0
    await page.route(`${endpoint}/approval`, route => route.fulfill(failed ? { status, json: { detail: 'API unavailable' } } : { json: pending }))
    await page.route(`${endpoint}/generate`, route => { posts++; return route.abort() })
    await page.goto('/tickets/TK-75')
    await expect(panel(page).getByRole('alert')).toContainText(`HTTP ${status}`)
    await expect(generateButton(page)).toHaveCount(0)
    expect(posts).toBe(0)
    failed = false
    await panel(page).getByRole('button', { name: 'Tải lại bản nháp' }).click()
    await expect(editor(page)).toHaveValue(pending.draft)
    expect(posts).toBe(0)
  })
}

test('network failure and invalid approval state do not become a new draft', async ({ page }) => {
  await session(page)
  let invalid = false
  await page.route(`${endpoint}/approval`, route => invalid ? route.fulfill({ json: { ...pending, approval_status: 'UNKNOWN' } }) : route.abort())
  await page.goto('/tickets/TK-75')
  await expect(panel(page).getByRole('alert')).toBeVisible()
  await expect(generateButton(page)).toHaveCount(0)
  invalid = true
  await panel(page).getByRole('button', { name: 'Tải lại bản nháp' }).click()
  await expect(panel(page).getByRole('alert')).toContainText('Trạng thái phê duyệt từ Backend không hợp lệ')
  await expect(generateButton(page)).toHaveCount(0)
})

for (const role of ['STAFF', 'ADMIN', 'ENGINEER', 'MANAGER']) {
  test(`${role} has the correct PENDING edit permissions`, async ({ page }) => {
    await session(page, role)
    await page.route(`${endpoint}/approval`, route => route.fulfill({ json: pending }))
    await page.goto('/tickets/TK-75')
    await expect(editor(page)).toHaveValue(pending.draft)
    const canReview = role === 'ENGINEER' || role === 'MANAGER'
    if (canReview) await expect(editor(page)).toBeEditable()
    else await expect(editor(page)).not.toBeEditable()
    await expect(panel(page).getByRole('button', { name: 'Phê duyệt', exact: true })).toHaveCount(canReview ? 1 : 0)
    await expect(panel(page).getByRole('button', { name: 'Từ chối', exact: true })).toHaveCount(canReview ? 1 : 0)
    await expect(panel(page).getByRole('button', { name: 'Xuất PDF' })).toHaveCount(0)
  })
}

for (const role of ['ENGINEER', 'MANAGER']) {
  for (const action of ['approve', 'reject'] as const) {
    test(`${role} sends edited draft on ${action} and reloads the saved decision`, async ({ page }) => {
      await session(page, role)
      let saved = { ...pending, rejection_reason: null as string | null }
      const draft = 'Nội dung đã chỉnh sửa\nDòng thứ hai.'
      const reason = 'Cần bổ sung serial'
      const status = action === 'approve' ? 'APPROVED' : 'REJECTED'
      await page.route(`${endpoint}/approval`, route => route.fulfill({ json: saved }))
      await page.route(`${endpoint}/${action}`, route => {
        expect(route.request().method()).toBe('PATCH')
        expect(route.request().postDataJSON()).toEqual(action === 'approve' ? { draft } : { draft, rejection_reason: reason })
        saved = { ...saved, draft, approval_status: status, rejection_reason: action === 'reject' ? reason : null }
        return route.fulfill({ json: { persisted: true, approval_status: status } })
      })
      await page.goto('/tickets/TK-75')
      await editor(page).fill(draft)
      if (action === 'reject') {
        await panel(page).getByRole('button', { name: 'Từ chối', exact: true }).click()
        const dialog = page.getByRole('dialog')
        await expect(dialog.getByRole('button', { name: 'Xác nhận từ chối' })).toBeDisabled()
        await dialog.getByLabel('Lý do từ chối').fill(reason)
        await dialog.getByRole('button', { name: 'Xác nhận từ chối' }).click()
      } else await panel(page).getByRole('button', { name: 'Phê duyệt', exact: true }).click()
      const label = action === 'approve' ? 'Đã duyệt' : 'Đã từ chối'
      await expect(panel(page).getByRole('status')).toHaveText(label)
      await expect(editor(page)).not.toBeEditable()
      await page.reload()
      await expect(panel(page).getByRole('status')).toHaveText(label)
      await expect(editor(page)).toHaveValue(draft)
      await expect(editor(page)).not.toBeEditable()
      if (action === 'reject') await expect(panel(page)).toContainText(reason)
      await expect(generateButton(page)).toHaveCount(0)
      await expect(panel(page).getByRole('button', { name: 'Xuất PDF' })).toHaveCount(action === 'approve' && role === 'ENGINEER' ? 1 : 0)
    })
  }
}

test('failed persistence preserves the edited draft and does not fake approval', async ({ page }) => {
  await session(page)
  await page.route(`${endpoint}/approval`, route => route.fulfill({ json: pending }))
  await page.route(`${endpoint}/approve`, route => route.fulfill({ json: { persisted: false, approval_status: 'APPROVED' } }))
  await page.goto('/tickets/TK-75')
  await editor(page).fill('Chưa lưu')
  await panel(page).getByRole('button', { name: 'Phê duyệt', exact: true }).click()
  await expect(panel(page).getByRole('alert')).toContainText('Backend chưa xác nhận')
  await expect(editor(page)).toHaveValue('Chưa lưu')
  await expect(editor(page)).toBeEditable()
  await expect(panel(page).getByRole('button', { name: 'Xuất PDF' })).toHaveCount(0)
})

test('downloads response bytes from the PDF endpoint, not a locally generated document', async ({ page }) => {
  const token = await session(page)
  await page.route(`${endpoint}/approval`, route => route.fulfill({ json: { ...pending, approval_status: 'APPROVED' } }))
  // Binary fixture is used only in the test; production downloads the Backend response unchanged.
  const bytes = Buffer.from('%PDF-1.4\n%CRM75 test response\n%%EOF\n')
  await page.route(`${endpoint}/export`, route => {
    expect(route.request().method()).toBe('GET')
    expect(route.request().headers().authorization).toBe(`Bearer ${token}`)
    return route.fulfill({ contentType: 'application/pdf', headers: { 'Content-Disposition': 'attachment; filename="SongNhat_Response_TK-75.pdf"' }, body: bytes })
  })
  await page.goto('/tickets/TK-75')
  const downloaded = page.waitForEvent('download')
  await panel(page).getByRole('button', { name: 'Xuất PDF' }).click()
  const file = await downloaded
  expect(file.suggestedFilename()).toBe('SongNhat_Response_TK-75.pdf')
  expect(await readFile(await file.path())).toEqual(bytes)
})

test('reports Backend export denial and invalid PDF without downloading', async ({ page }) => {
  await session(page)
  await page.route(`${endpoint}/approval`, route => route.fulfill({ json: { ...pending, approval_status: 'APPROVED' } }))
  let deny = true
  let downloads = 0
  page.on('download', () => { downloads++ })
  await page.route(`${endpoint}/export`, route => deny
    ? route.fulfill({ status: 403, json: { detail: 'Response must be approved by an ENGINEER' } })
    : route.fulfill({ contentType: 'application/pdf', body: 'not a PDF' }))
  await page.goto('/tickets/TK-75')
  const button = panel(page).getByRole('button', { name: 'Xuất PDF' })
  await button.click()
  await expect(panel(page).getByRole('alert')).toContainText('HTTP 403')
  deny = false
  await button.click()
  await expect(panel(page).getByRole('alert')).toContainText('Tệp PDF từ Backend không hợp lệ')
  expect(downloads).toBe(0)
})
