import { expect, test } from '@playwright/test'

test('TicketDetail opens the cited passage and routes to the original document', async ({ page }) => {
  const encode = (value: object) => Buffer.from(JSON.stringify(value)).toString('base64url')
  const token = `${encode({ alg: 'HS256' })}.${encode({ sub: 'staff@example.com', role: 'STAFF', exp: Math.floor(Date.now() / 1000) + 3600 })}.test`
  await page.addInitScript(value => localStorage.setItem('access_token', value), token)
  await page.route('**/api/auth/me', route => route.fulfill({
    json: { id: 'staff-1', email: 'staff@example.com', full_name: 'Support Staff', role: 'STAFF' },
  }))
  await page.route('**/api/tickets?*', route => route.fulfill({
    json: [{ id: 'ticket-62', ticket_number: 'TK-62', product_id: 'product-1', subject: 'Kiểm tra trích dẫn' }],
  }))
  const citation = {
    document_title: 'Hướng dẫn kỹ thuật',
    document_code: 'DOC-62',
    section: '4.2 · Kiểm tra thiết bị',
    page_number: 27,
    content_snippet: 'Đây là đoạn trích dùng để đối chiếu.',
    revision: 'REV 02',
  }
  await page.route('**/api/tickets/ticket-62/copilot/generate', route => route.fulfill({
    json: {
      intent: 'DOCUMENT_REQUEST',
      draft: 'Vui lòng đối chiếu tài liệu.',
      citations: [
        { ...citation, passage_id: 'p1', status: 'superseded', supersession_ref: 'DOC-63', deep_link: 'https://docs.example.test/manual.pdf' },
        { ...citation, passage_id: 'p2', status: 'withdrawn', deep_link: 'javascript:alert(1)', stable_ref: 'DOC-62 trang 27' },
        { ...citation, passage_id: 'p3', status: 'current', deep_link: 'https://docs.example.test/viewer#section-42' },
      ],
    },
  }))

  await page.goto('/tickets/TK-62')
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
