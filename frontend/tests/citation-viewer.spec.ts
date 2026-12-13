import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'

async function mockTicketSession(page: Page, role: 'STAFF' | 'ENGINEER' | 'MANAGER') {
  const encode = (value: object) => Buffer.from(JSON.stringify(value)).toString('base64url')
  const token = `${encode({ alg: 'HS256' })}.${encode({ sub: 'test@example.com', exp: Math.floor(Date.now() / 1000) + 3600 })}.test`
  await page.addInitScript(value => localStorage.setItem('access_token', value), token)
  await page.route('**/api/auth/me', route => route.fulfill({
    json: { id: 'test-1', email: 'test@example.com', full_name: 'Test User', role },
  }))
  await page.route('**/api/tickets?*', route => route.fulfill({
    json: [{ id: 'ticket-62', ticket_number: 'TK-62', product_id: 'product-1', subject: 'Kiểm tra trích dẫn' }],
  }))
  await page.route('**/api/tickets/ticket-62/notes', route => route.fulfill({ json: [] }))
  await page.route('**/api/tickets/ticket-62', route => route.fulfill({
    json: { id: 'ticket-62', ticket_number: 'TK-62', product_id: 'product-1', subject: 'Kiểm tra trích dẫn' },
  }))
}

test('KnowledgeBase renders citation metadata from the API without demo data', async ({ page }) => {
  await mockTicketSession(page, 'STAFF')
  await page.route('**/api/knowledge/passages?*', route => route.fulfill({
    json: {
      total: 1,
      items: [{
        id: 'passage-76',
        product_code: 'MOTORS',
        product_name: 'Motors',
        passage_content: 'Đoạn trích từ kho tri thức.',
        metadata: { extraction_time: '2025-06-02T10:00:00+07:00', source_updated_at: '2025-06-01' },
        citation: {
          document_title: 'Tài liệu kỹ thuật',
          document_code: 'DOC-76',
          section: '4.2 - Kiểm tra thiết bị',
          page_number: 27,
          version: 'REV 02',
          status: null,
          deep_link: null,
          stable_ref: null,
          supersession_ref: 'DOC-77',
        },
      }],
    },
  }))

  const response = page.waitForResponse('**/api/knowledge/passages?*')
  await page.goto('/knowledge-base?search=DOC-76&product=Motors')
  const request = (await response).request()
  const params = new URL(request.url()).searchParams
  expect(Object.fromEntries(params)).toEqual({ page: '0', size: '12', q: 'DOC-76', product: 'Motors' })
  expect(request.headers().authorization).toMatch(/^Bearer /)
  await expect(page.getByRole('article').filter({ hasText: 'Đoạn trích từ kho tri thức.' })).toHaveCount(1)
  await expect(page.getByText(/Bộ dữ liệu minh họa/)).toHaveCount(0)
  await page.getByRole('button', { name: 'Xem nguồn DOC-76' }).click()
  const dialog = page.getByRole('dialog')
  const metadata = dialog.getByRole('complementary', { name: 'Thông tin tài liệu nguồn' })
  await expect(metadata.getByText('Chưa rõ hiệu lực')).toBeVisible()
  await expect(metadata.locator('time').nth(0)).toHaveAttribute('datetime', '2025-06-02T10:00:00+07:00')
  await expect(metadata.locator('time').nth(1)).toHaveAttribute('datetime', '2025-06-01')
  await expect(metadata.getByRole('link', { name: 'DOC-77' })).toHaveAttribute('href', '/knowledge-base?ref=DOC-77')
  for (const value of ['DOC-76', 'Trang 27', '4.2 - Kiểm tra thiết bị', 'REV 02']) {
    await expect(metadata.getByText(value, { exact: true })).toBeVisible()
  }
  await expect(dialog.getByText('Tài liệu đã hết hiệu lực')).toHaveCount(0)
})

test('TicketDetail opens the cited passage and routes to the original document', async ({ page }) => {
  await mockTicketSession(page, 'STAFF')
  const citation = {
    document_title: 'Hướng dẫn kỹ thuật',
    document_code: 'DOC-62',
    section: '4.2 · Kiểm tra thiết bị',
    page_number: 27,
    content_snippet: 'Đây là đoạn trích dùng để đối chiếu.',
    revision: 'REV 02',
  }
  await page.route('**/api/tickets/ticket-62/copilot/approval', route => route.fulfill({
    json: {
      intent: 'DOCUMENT_REQUEST',
      approval_status: 'PENDING',
      draft: 'Vui lòng đối chiếu tài liệu.',
      citations: [
        { ...citation, passage_id: 'p1', status: 'superseded', supersession_ref: 'DOC-63', deep_link: 'https://docs.example.test/manual.pdf' },
        { ...citation, passage_id: 'p2', status: 'withdrawn', deep_link: 'javascript:alert(1)', stable_ref: 'DOC-62 trang 27' },
        { ...citation, passage_id: 'p3', status: 'current', deep_link: 'https://docs.example.test/viewer#section-42' },
      ],
    },
  }))

  await page.goto('/tickets/TK-62')
  await expect(page.getByRole('button', { name: 'Xóa ticket', exact: true })).toHaveCount(0)
  const citations = page.getByRole('button', { name: /Xem tài liệu nguồn/ })
  const dialog = page.getByRole('dialog')
  const passage = dialog.getByRole('region', { name: 'Đoạn trích nguồn' })

  await expect(citations.nth(0)).toContainText('Tài liệu đã hết hiệu lực')
  await citations.nth(0).click()
  await expect(dialog.getByRole('heading', { name: citation.document_title })).toBeVisible()
  await expect(dialog).toContainText(citation.document_code)
  await expect(dialog).toContainText(citation.section)
  await expect(dialog).toContainText('Trang 27')
  await expect(dialog).toContainText(citation.revision)
  await expect(dialog).toContainText('DOC-63')
  await expect(passage).toBeFocused()
  await expect(passage).toBeInViewport()
  await expect(passage.locator('mark')).toHaveText(citation.content_snippet)
  await expect(dialog.getByRole('link', { name: 'Mở tài liệu gốc' })).toHaveAttribute('href', 'https://docs.example.test/manual.pdf#page=27')
  await page.keyboard.press('Escape')
  await expect(citations.nth(0)).toBeFocused()

  await citations.nth(1).click()
  await expect(dialog).toContainText('Tài liệu đã hết hiệu lực')
  await expect(dialog).toContainText('DOC-62 trang 27')
  await expect(dialog.getByRole('link', { name: 'Mở tài liệu gốc' })).toHaveCount(0)
  await page.keyboard.press('Escape')

  await citations.nth(2).click()
  await expect(dialog.getByText('Tài liệu đã hết hiệu lực')).toHaveCount(0)
  await expect(dialog.getByRole('link', { name: 'Mở tài liệu gốc' })).toHaveAttribute('href', 'https://docs.example.test/viewer#section-42')
})

test('a saved HOLD package is read only and does not trigger generation or review', async ({ page }) => {
  await mockTicketSession(page, 'ENGINEER')
  let generationRequests = 0
  await page.route('**/api/tickets/ticket-62/copilot/generate', route => {
    generationRequests++
    return route.abort()
  })
  await page.route('**/api/tickets/ticket-62/copilot/approval', route => route.fulfill({
    json: { intent: 'DOCUMENT_REQUEST', approval_status: 'PENDING', draft: 'Đang tạm giữ.', status: 'HOLD', hold_reason: 'Vượt giới hạn token' },
  }))
  await page.goto('/tickets/TK-62')
  await expect(page.getByRole('heading', { name: 'TẠM GIỮ XỬ LÝ — HOLD' })).toBeVisible()
  await expect(page.getByRole('alert')).toContainText('Vượt giới hạn token')
  await expect(page.getByLabel('Nội dung phản hồi khách hàng')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Phê duyệt', exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Từ chối', exact: true })).toHaveCount(0)
  expect(generationRequests).toBe(0)
})

test('ticket deletion waits for the API and keeps the ticket on failure', async ({ page }) => {
  await mockTicketSession(page, 'MANAGER')
  await page.route('**/api/tickets/ticket-62/copilot/approval', route => route.fulfill({ status: 404, json: { detail: `No Copilot approval package found for ticket '${route.request().url().split('/').at(-3)}'` } }))
  let attempts = 0
  await page.route('**/api/tickets/ticket-62', route => {
    if (route.request().method() === 'GET') return route.fallback()
    expect(route.request().method()).toBe('DELETE')
    attempts++
    return route.fulfill({ status: attempts === 1 ? 403 : 204 })
  })
  await page.goto('/tickets/TK-62')
  await page.getByRole('button', { name: 'Xóa ticket', exact: true }).click()
  const confirm = page.getByRole('button', { name: 'Xác nhận xóa', exact: true })
  await confirm.click()
  await expect(page.getByRole('alert')).toContainText('Bạn không có quyền xóa ticket.')
  await expect(page).toHaveURL('/tickets/TK-62')
  await confirm.click()
  await expect(page).toHaveURL('/tickets')
  await expect(page.getByRole('button', { name: 'TK-62', exact: true })).toHaveCount(0)
})
