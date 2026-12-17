import { expect, test, type Page } from '@playwright/test'
import { writeFile } from 'node:fs/promises'

const endpoint = '**/api/tickets/ticket-121/copilot'
const pending = { intent: 'DOCUMENT_REQUEST', draft: 'Nội dung đã kiểm tra.', citations: [], status: 'COMPLETED', approval_status: 'PENDING', rejection_reason: null }
const approved = { ...pending, approval_status: 'APPROVED', approval_expires_at: new Date(Date.now() + 3_600_000).toISOString(), is_approval_valid: true, can_export: true }
const missing = { status: 404, json: { detail: "No Copilot approval package found for ticket 'ticket-121'" } }
const panel = (page: Page) => page.locator('.crm30-review')
const exportButton = (page: Page) => panel(page).getByRole('button', { name: 'Xuất PDF' })
const editor = (page: Page) => panel(page).getByLabel('Nội dung phản hồi khách hàng')

async function session(page: Page, role = 'ENGINEER') {
  const email = 'crm121@example.test'
  const token = `e30.${Buffer.from(JSON.stringify({ sub: email, exp: Math.floor(Date.now() / 1000) + 3600 })).toString('base64url')}.test`
  const ticket = { id: 'ticket-121', ticket_number: 'TK-121', subject: 'Ticket kiểm thử CRM-121', status: 'PENDING_REVIEW', product_id: 'product-1', priority: 'HIGH', description: 'Kiểm tra tài liệu kỹ thuật.' }
  await page.addInitScript(value => localStorage.setItem('access_token', value), token)
  await page.route('**/api/auth/me', route => route.fulfill({ json: { id: 'user-121', email, full_name: 'CRM-121', role } }))
  await page.route('**/api/tickets?*', route => route.fulfill({ json: [ticket] }))
  await page.route('**/api/tickets/options', route => route.fulfill({ json: { products: [], categories: [] } }))
  await page.route('**/api/tickets/ticket-121', route => route.fulfill({ json: ticket }))
  await page.route('**/api/tickets/ticket-121/notes', route => route.fulfill({ json: [] }))
  await page.route('**/api/v1/admin/dashboard/kpis', route => route.fulfill({ json: { useful_assistance_rate: 0, escalation_rate: 0, total_packages: 0, useful_packages: 0, escalated_packages: 0, total_tickets: 1 } }))
  await page.route('**/api/v1/dashboard/summary', route => route.fulfill({ json: {} }))
  return ticket
}

test('live editor lists every placeholder and approves only once all are fixed', async ({ page }, info) => {
  await session(page)
  let calls = 0
  let saved = pending
  await page.route(`${endpoint}/approval`, route => route.fulfill({ json: saved }))
  await page.route(`${endpoint}/approve`, route => {
    calls++
    expect(route.request().postDataJSON()).toEqual({ draft: 'Đã xác minh nội dung.' })
    saved = { ...pending, draft: 'Đã xác minh nội dung.', approval_status: 'APPROVED' }
    return route.fulfill({ json: { persisted: true, approval_status: 'APPROVED' } })
  })
  await page.goto('/tickets/TK-121')
  const approve = panel(page).getByRole('button', { name: 'Phê duyệt', exact: true })
  await editor(page).fill('Thiết bị {{model}}, [serial], <firmware>, TODO, TBD, TODO.')
  const alert = panel(page).getByRole('alert')
  await expect(alert.getByRole('listitem')).toHaveText(['{{model}}', '[serial]', '<firmware>', 'TODO', 'TBD'])
  await expect(approve).toBeDisabled()
  expect(calls).toBe(0)
  await panel(page).screenshot({ path: info.outputPath('placeholder-locked.png') })
  await editor(page).fill('Đã xác minh nội dung.')
  await expect(alert).toHaveCount(0)
  await expect(approve).toBeEnabled()
  await approve.click()
  await expect(exportButton(page)).toBeEnabled()
  expect(calls).toBe(1)
})

test('persisted approved draft with placeholders cannot export without reapproval', async ({ page }) => {
  await session(page)
  let calls = 0
  await page.route(`${endpoint}/approval`, route => route.fulfill({ json: { ...approved, draft: 'Model {{model}}' } }))
  await page.route(`${endpoint}/export`, route => { calls++; return route.abort() })
  await page.goto('/tickets/TK-121')
  await expect(exportButton(page)).toBeDisabled()
  await expect(panel(page).getByRole('button', { name: 'Duyệt lại' })).toBeDisabled()
  await editor(page).fill('Model đã xác minh')
  await expect(panel(page).getByRole('button', { name: 'Duyệt lại' })).toBeEnabled()
  await expect(exportButton(page)).toBeDisabled()
  expect(calls).toBe(0)
})

const conflicts = [
  { name: 'approval-expired', data: { detail: 'Phê duyệt đã hết hạn sau 1 ngày làm việc — vui lòng phê duyệt lại trước khi xuất PDF (REV 02).' }, message: 'Phê duyệt đã hết hạn' },
  { name: 'content-mismatch', data: { detail: 'Nội dung phản hồi gửi khách đã thay đổi so với bản được phê duyệt (approved_text_hash mismatch - REV 02/03).' }, message: 'Nội dung bản nháp sai lệch' },
  { name: 'unfilled-placeholder', data: { detail: 'Draft contains unresolved placeholders' }, message: 'Bản nháp còn placeholder chưa điền' },
  { name: 'source-version-drift', data: { detail: { code: 'SOURCE_VERSION_CHANGED', message: "Phiên bản nguồn trích dẫn 'DOC-121' đã thay đổi ('REV-8' -> 'REV-9') — cần phê duyệt lại (REV 02/07)." } }, message: 'Tài liệu nguồn đã thay đổi phiên bản' },
]

for (const scenario of conflicts) {
  test(`Export HTTP 409 — ${scenario.name}`, async ({ page }, info) => {
    await session(page)
    let calls = 0
    let downloads = 0
    page.on('download', () => { downloads++ })
    // All approval reads remain apparently valid, including the pre-export recheck.
    // A real browser fetch must reach /export and receive a synthetic HTTP 409.
    await page.route(`${endpoint}/approval`, route => route.fulfill({ json: approved }))
    await page.route(`${endpoint}/export`, route => {
      calls++
      expect(route.request().method()).toBe('GET')
      return route.fulfill({ status: 409, json: scenario.data })
    })
    await page.goto('/tickets/TK-121')
    await expect(exportButton(page)).toBeEnabled()
    const received = page.waitForResponse(response => new URL(response.url()).pathname.endsWith('/copilot/export'))
    await exportButton(page).click()
    const response = await received
    expect(response.status()).toBe(409)
    expect(await response.json()).toEqual(scenario.data)
    const banner = panel(page).getByRole('alert')
    await expect(banner).toContainText('HTTP 409')
    await expect(banner).toContainText(scenario.message)
    await expect(banner).toHaveClass(/is-error/)
    await expect(banner).toHaveCSS('background-color', 'rgb(255, 241, 243)')
    await expect(banner.getByRole('link', { name: 'Mở Kho tri thức tra cứu thủ công' })).toHaveAttribute('href', '/knowledge-base')
    await expect(exportButton(page)).toBeDisabled()
    // Even after refreshing approval from the server the original denial remains.
    await panel(page).getByRole('button', { name: 'Đồng bộ vòng đời' }).click()
    await expect(banner).toContainText(scenario.message)
    await expect(exportButton(page)).toBeDisabled()
    expect(calls).toBe(1)
    expect(downloads).toBe(0)
    const screenshot = info.outputPath(`${scenario.name}.png`)
    await page.evaluate(() => window.scrollTo(0, 0))
    await page.screenshot({ fullPage: true, path: screenshot })
    await banner.scrollIntoViewIfNeeded()
    await banner.screenshot({ path: info.outputPath(`${scenario.name}-banner.png`) })
    await exportButton(page).screenshot({ path: info.outputPath(`${scenario.name}-export-disabled.png`) })
    const record = info.outputPath(`${scenario.name}.json`)
    await writeFile(record, JSON.stringify({
      mode: 'Playwright route.fulfill (mock API response; actual browser fetch and FE rendering)',
      method: response.request().method(), url: response.url(), status: response.status(), response: scenario.data,
      banner: await banner.innerText(), exportDisabled: await exportButton(page).isDisabled(), exportRequests: calls, downloads,
    }, null, 2))
    await info.attach('direct-http-response-and-ui', { path: record, contentType: 'application/json' })
    await info.attach('screenshot', { path: screenshot, contentType: 'image/png' })
  })
}

for (const status of [403, 503]) {
  test(`Export HTTP ${status} gives a red banner and locks export`, async ({ page }) => {
    await session(page, 'STAFF')
    const code = status === 403 ? 'APPROVAL_REVOKED' : 'AI_EMERGENCY_DISABLED'
    await page.route(`${endpoint}/approval`, route => route.fulfill({ json: approved }))
    await page.route(`${endpoint}/export`, route => route.fulfill({ status, json: { detail: { code } } }))
    await page.goto('/tickets/TK-121')
    const received = page.waitForResponse(response => response.url().endsWith('/copilot/export'))
    await exportButton(page).click()
    expect((await received).status()).toBe(status)
    await expect(panel(page).getByRole('alert')).toContainText(status === 403 ? 'Phê duyệt bị vô hiệu hóa' : 'Công tắc tắt khẩn AI đang bật')
    await expect(panel(page).getByRole('alert')).toContainText(`HTTP ${status}`)
    await expect(exportButton(page)).toBeDisabled()
  })
}

test('emergency disabled during generation shows manual fallback without a draft', async ({ page }) => {
  await session(page)
  await page.route(`${endpoint}/approval`, route => route.fulfill(missing))
  await page.route(`${endpoint}/generate`, route => route.fulfill({ status: 503, json: { detail: 'AI_EMERGENCY_DISABLED' } }))
  await page.goto('/tickets/TK-121')
  await panel(page).getByRole('button', { name: 'Tạo bản nháp' }).click()
  await expect(panel(page).getByRole('alert')).toContainText('Công tắc tắt khẩn AI đang bật')
  await expect(panel(page).getByRole('link', { name: 'Mở Kho tri thức tra cứu thủ công' })).toBeVisible()
  await expect(exportButton(page)).toHaveCount(0)
})

test('structured rejection requires category and detail; persists both using rejection_reason', async ({ page }, info) => {
  await session(page)
  let saved = pending
  await page.route(`${endpoint}/approval`, route => route.fulfill({ json: saved }))
  await page.route(`${endpoint}/reject`, route => {
    expect(route.request().postDataJSON()).toEqual({ draft: pending.draft, rejection_reason: '[Nội dung nguy hiểm] Thiếu xác minh an toàn.' })
    saved = { ...pending, approval_status: 'REJECTED', rejection_reason: '[Nội dung nguy hiểm] Thiếu xác minh an toàn.' }
    return route.fulfill({ json: { persisted: true, approval_status: 'REJECTED' } })
  })
  await page.goto('/tickets/TK-121')
  await panel(page).getByRole('button', { name: 'Từ chối', exact: true }).click()
  const dialog = page.getByRole('dialog')
  const confirm = dialog.getByRole('button', { name: 'Xác nhận từ chối' })
  await expect(confirm).toBeDisabled()
  await dialog.getByLabel('Danh mục lý do').selectOption('Nội dung nguy hiểm')
  await expect(confirm).toBeDisabled()
  await dialog.getByLabel('Ghi chú chi tiết').fill('Thiếu xác minh an toàn.')
  await expect(confirm).toBeEnabled()
  await dialog.screenshot({ path: info.outputPath('structured-rejection.png') })
  await confirm.click()
  await expect(panel(page)).toContainText('[Nội dung nguy hiểm] Thiếu xác minh an toàn.')
})

test('technical metadata displays each latency separately and locked source version', async ({ page }, info) => {
  await session(page)
  await page.route(`${endpoint}/approval`, route => route.fulfill({ json: { ...pending, retrieval_latency_ms: 0, generation_latency_ms: 567, source_versions: { 'DOC-121': 'REV-9', 'DOC-122': 'REV-3' } } }))
  await page.goto('/tickets/TK-121')
  const technical = panel(page).getByRole('region', { name: 'Thông tin kỹ thuật' })
  await expect(technical.locator('dd').nth(0)).toHaveText('0 ms')
  await expect(technical.locator('dd').nth(1)).toHaveText('567 ms')
  await expect(technical.getByRole('listitem')).toHaveText(['DOC-121: REV-9', 'DOC-122: REV-3'])
  await technical.screenshot({ path: info.outputPath('technical-metadata.png') })
})

test('legacy total latency is not presented as a fabricated timing split', async ({ page }) => {
  await session(page)
  await page.route(`${endpoint}/approval`, route => route.fulfill({ json: { ...pending, latency_ms: 980 } }))
  await page.goto('/tickets/TK-121')
  const technical = panel(page).getByRole('region', { name: 'Thông tin kỹ thuật' })
  await expect(technical.locator('dd')).toHaveText(['Backend chưa cung cấp', 'Backend chưa cung cấp', '980 ms', 'Backend chưa cung cấp'])
})

for (const role of ['STAFF', 'ENGINEER']) {
  test(`${role} escalates without generating Copilot on a new ticket`, async ({ page }, info) => {
    const initial = await session(page, role)
    let current = { ...initial, is_hazard_escalated: false, hazard_reason: '' }
    let mutations = 0
    let generates = 0
    await page.route(`${endpoint}/approval`, route => route.fulfill(missing))
    await page.route(`${endpoint}/generate`, route => { generates++; return route.abort() })
    await page.route('**/api/tickets/ticket-121', route => {
      if (route.request().method() === 'PATCH') {
        mutations++
        const payload = route.request().postDataJSON()
        expect(payload).toEqual({
          is_hazard_escalated: true,
          hazard_reason: 'Nhân viên yêu cầu chuyển cấp khẩn thủ công (không sinh phản hồi AI).',
          priority: 'CRITICAL',
        })
        current = { ...current, ...payload }
        return route.fulfill({ json: { data: current } })
      }
      return route.fulfill({ json: current })
    })
    await page.goto('/tickets/TK-121')
    const action = page.getByRole('button', { name: 'Chuyển cấp khẩn ngay (không cần đợi AI)' })
    await expect(action).toBeEnabled()
    await expect(panel(page).getByRole('button', { name: 'Tạo bản nháp' })).toBeVisible()
    await page.getByRole('region', { name: 'Chuyển cấp khẩn' }).screenshot({ path: info.outputPath(`escalation-${role}-before.png`) })
    const received = page.waitForResponse(response => response.request().method() === 'PATCH' && response.url().endsWith('/api/tickets/ticket-121'))
    await action.click()
    expect((await received).status()).toBe(200)
    const escalation = page.getByRole('region', { name: 'Chuyển cấp khẩn' })
    await expect(escalation).toContainText('Backend đã xác nhận chuyển cấp khẩn')
    await expect(escalation).toContainText('Đã chuyển cấp khẩn')
    await expect(page.getByRole('region', { name: 'Cảnh báo an toàn khẩn cấp' })).toBeVisible()
    await expect(panel(page).getByRole('button', { name: 'Tạo bản nháp' })).toHaveCount(0)
    await expect(page.getByRole('combobox', { name: 'Trạng thái', exact: true })).toHaveValue('PENDING_REVIEW')
    expect(mutations).toBe(1)
    expect(generates).toBe(0)
    await page.evaluate(() => window.scrollTo(0, 0))
    await page.screenshot({ fullPage: true, path: info.outputPath(`escalation-${role}.png`) })
    await page.reload()
    await expect(page.getByRole('region', { name: 'Chuyển cấp khẩn' })).toContainText('Đã chuyển cấp khẩn')
    await expect(action).toHaveCount(0)
    expect(generates).toBe(0)
  })
}

for (const role of ['ADMIN', 'MANAGER']) {
  test(`${role} does not get the emergency escalation action`, async ({ page }) => {
    await session(page, role)
    await page.route(`${endpoint}/approval`, route => route.fulfill(missing))
    await page.goto('/tickets/TK-121')
    await expect(panel(page).getByRole('button', { name: 'Tạo bản nháp' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Chuyển cấp khẩn ngay (không cần đợi AI)' })).toHaveCount(0)
  })
}

test('escalation never displays success after Backend denial', async ({ page }) => {
  const initial = await session(page, 'STAFF')
  await page.route(`${endpoint}/approval`, route => route.fulfill(missing))
  await page.route('**/api/tickets/ticket-121', route => route.request().method() === 'PATCH'
    ? route.fulfill({ status: 403, json: { detail: 'Not authorized' } })
    : route.fulfill({ json: initial }))
  await page.goto('/tickets/TK-121')
  const action = page.getByRole('button', { name: 'Chuyển cấp khẩn ngay (không cần đợi AI)' })
  await action.click()
  const escalation = page.getByRole('region', { name: 'Chuyển cấp khẩn' })
  await expect(escalation.getByRole('alert')).toContainText('HTTP 403')
  await expect(escalation).not.toContainText('Backend đã xác nhận chuyển cấp khẩn')
  await expect(action).toBeEnabled()
})

test('source drift without machine code is mapped to Vietnamese and locked', async ({ page }) => {
  await session(page)
  await page.route(`${endpoint}/approval`, route => route.fulfill({ json: approved }))
  await page.route(`${endpoint}/export`, route => route.fulfill({ status: 409, json: { detail: "Phiên bản nguồn trích dẫn 'source-id-0123456789' đã thay đổi ('v1' -> 'v2') — cần phê duyệt lại (REV 02/07)." } }))
  await page.goto('/tickets/TK-121')
  await exportButton(page).click()
  await expect(panel(page).getByRole('alert')).toContainText('Tài liệu nguồn đã thay đổi phiên bản')
  await expect(exportButton(page)).toBeDisabled()
})
