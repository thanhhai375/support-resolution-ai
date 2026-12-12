import { expect, test, type Page } from '@playwright/test'

const ticket = {
  id: 'ticket-96', ticket_number: 'TK-96', subject: 'Ticket CRM-96',
  description: 'Biến tần ABC-123, lỗi ERR-42.', status: 'PENDING_REVIEW',
}
const endpoint = '**/api/tickets/ticket-96/copilot'
const missing = { status: 404, json: { detail: "No Copilot approval package found for ticket 'ticket-96'" } }
const pending = { intent: 'TECHNICAL_ESCALATION', draft: 'Bản nháp Copilot', citations: [], status: 'COMPLETED', approval_status: 'PENDING' }
const panel = (page: Page) => page.locator('.crm30-review')
const banner = (page: Page) => panel(page).getByRole('alert').filter({ hasText: 'TẠM GIỮ XỬ LÝ — HOLD' })
const knowledgeLink = (page: Page) => panel(page).getByRole('link', { name: 'Mở Kho tri thức tra cứu thủ công' })
const missingFallback = 'Backend chưa cung cấp từ khóa tra cứu và mẫu phản hồi thủ công.'
const whitelistHeading = 'Quy trình kỹ thuật chuẩn'
const verifiedLabel = 'Đã xác minh'
const unverifiedLabel = 'Chưa xác minh'

async function session(page: Page, role = 'ENGINEER') {
  const email = 'crm96@example.test'
  const token = `e30.${Buffer.from(JSON.stringify({ sub: email, exp: Math.floor(Date.now() / 1000) + 3600 })).toString('base64url')}.test`
  await page.addInitScript(value => localStorage.setItem('access_token', value), token)
  await page.route('**/api/auth/me', route => route.fulfill({ json: { id: 'user-96', email, full_name: 'CRM-96', role } }))
  await page.route('**/api/tickets?*', route => route.fulfill({ json: [ticket] }))
  await page.route('**/api/tickets/options', route => route.fulfill({ json: { products: [], categories: [] } }))
  await page.route('**/api/tickets/ticket-96', route => route.fulfill({ json: ticket }))
  await page.route('**/api/tickets/ticket-96/notes', route => route.fulfill({ json: [] }))
}

async function expectHoldActionsBlocked(page: Page) {
  await expect(panel(page).getByLabel('Nội dung phản hồi khách hàng')).toHaveCount(0)
  for (const action of ['Phê duyệt', 'Duyệt lại', 'Từ chối', 'Xuất PDF']) {
    await expect(panel(page).getByRole('button', { name: action, exact: true })).toHaveCount(0)
  }
  await expect(page.getByRole('button', { name: 'Dùng gợi ý' })).toBeDisabled()
  await expect(panel(page).getByText('Phê duyệt và xuất PDF đang bị khóa.')).toBeVisible()
}

const holdReasons = [
  ['BUDGET_EXHAUSTED', 'Đã chạm trần ngân sách 100 lượt gọi/tháng (OPS 06).'],
  ['CONTEXT_CAP_EXCEEDED', 'Ngữ cảnh vượt trần token đầu vào.'],
  ['PACKAGE_CALL_CAP_EXCEEDED', 'Gói hỗ trợ đã vượt trần tối đa 2 lượt gọi.'],
  ['PROVIDER_UNAVAILABLE', 'Lỗi từ provider LLM; kích hoạt chế độ HOLD an toàn.'],
  ['OTHER_REASON', 'Lý do mới do Backend trả về.'],
] as const

for (const [code, reason] of holdReasons) {
  test(`HOLD preserves ${code} from POST through the approval GET`, async ({ page }) => {
    await session(page)
    let saved = false
    const { approval_status: _, ...supportPackage } = pending
    const hold = { ...supportPackage, status: 'HOLD', draft: '', hold_reason: reason, missing_facts: ['Firmware'], next_step: 'Tra cứu tài liệu gốc.' }
    const longValue = code === 'BUDGET_EXHAUSTED' ? 'firmware'.repeat(18) : ''
    const keywords = ['Biến tần', 'ABC-123', 'ERR-42', longValue].filter(Boolean)
    const template = `  Chào quý khách,\n\nĐội hỗ trợ đang kiểm tra.${longValue ? `\n${longValue}` : ''}  `
    // The current approval endpoint serializes HOLD but omits these POST fields.
    await page.route(`${endpoint}/approval`, route => route.fulfill(saved ? { json: { ...hold, approval_status: 'PENDING' } } : missing))
    await page.route(`${endpoint}/generate`, route => {
      saved = true
      return route.fulfill({ json: {
        ...hold, hold_reason_code: code, model_version: 'songnhat-copilot-v2.1',
        manual_fallback: { search_keywords: keywords, response_template: template },
      } })
    })
    await page.goto('/tickets/TK-96')
    await panel(page).getByRole('button', { name: 'Tạo bản nháp' }).click()
    await expect(banner(page)).toContainText(reason)
    await expect(banner(page)).toContainText(code)
    await expect(banner(page)).toContainText('songnhat-copilot-v2.1')
    const facts = panel(page).getByRole('region', { name: 'Thông tin còn thiếu' })
    await expect(facts.getByText('1 mục', { exact: true })).toBeVisible()
    await expect(facts.getByRole('listitem')).toHaveText('Firmware')
    await expect(panel(page).getByRole('region', { name: 'Hướng dẫn xử lý' })).toContainText('Tra cứu tài liệu gốc.')
    const fallback = panel(page).getByRole('region', { name: 'Tra cứu tài liệu thủ công' })
    await expect(fallback.getByText('Manual Fallback · SUP-08', { exact: true })).toBeVisible()
    await expect(fallback.getByRole('region', { name: 'Từ khóa tra cứu' }).getByRole('listitem')).toHaveText(keywords)
    const templateSection = fallback.getByRole('region', { name: 'Mẫu phản hồi thủ công' })
    await expect(templateSection.getByText('Chỉ đọc', { exact: true })).toBeVisible()
    await expect.poll(() => templateSection.locator('pre').textContent()).toBe(template)
    await expectHoldActionsBlocked(page)
    await expect(knowledgeLink(page)).toHaveAttribute('href', '/knowledge-base?search=ABC-123')

    if (code === 'BUDGET_EXHAUSTED') {
      await expect(banner(page)).toHaveCSS('background-color', 'rgb(255, 247, 233)')
      for (const width of [320, 390]) {
        await page.setViewportSize({ width, height: 844 })
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
        expect(await fallback.evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true)
        expect(await knowledgeLink(page).evaluate(element => {
          const container = element.parentElement!
          const { paddingLeft, paddingRight } = getComputedStyle(container)
          return Math.abs(container.clientWidth - parseFloat(paddingLeft) - parseFloat(paddingRight) - element.getBoundingClientRect().width) <= 1
        })).toBe(true)
      }
      await page.reload()
      await expect(banner(page)).toContainText(reason)
      await expect(banner(page).getByText('Backend chưa cung cấp', { exact: true })).toBeVisible()
      await expect(panel(page).getByText(missingFallback, { exact: true })).toBeVisible()
      await expect(knowledgeLink(page)).toHaveAttribute('href', '/knowledge-base?search=')
      await expectHoldActionsBlocked(page)
    }

    if (code === 'PROVIDER_UNAVAILABLE') {
      const knowledgeRequest = page.waitForRequest(request => new URL(request.url()).pathname === '/api/knowledge/passages')
      await page.route('**/api/knowledge/passages?*', route => route.fulfill({ json: { items: [], total: 0 } }))
      await knowledgeLink(page).click()
      await expect(page).toHaveURL('/knowledge-base?search=ABC-123')
      await expect(page.getByRole('searchbox')).toHaveValue('ABC-123')
      expect(new URL((await knowledgeRequest).url()).searchParams.get('q')).toBe('ABC-123')
    }
  })
}

test('HOLD from approval accepts missing draft, shows SUP-02 facts and ignores malformed fallback fields', async ({ page }) => {
  await session(page)
  await page.route(`${endpoint}/approval`, route => route.fulfill({ json: {
    intent: pending.intent, status: 'HOLD', approval_status: 'APPROVED', is_approval_expired: true,
    hold_reason: 'SUP-02: Thiếu điều kiện tiên quyết bắt buộc trước khi cấp quy trình kỹ thuật.',
    missing_facts: ['exact_model', 'firmware_version', 'required_prerequisites', 1],
    next_step: 'Xác minh điều kiện tiên quyết.',
    hold_reason_code: 42, model_version: {}, manual_fallback: { search_keywords: [17, ' '], response_template: ['invalid'] },
  } }))
  await page.goto('/tickets/TK-96')
  await expect(banner(page)).toContainText('SUP-02: Thiếu điều kiện tiên quyết bắt buộc')
  for (const fact of ['exact_model', 'firmware_version', 'required_prerequisites']) {
    await expect(panel(page).getByText(fact, { exact: true })).toBeVisible()
  }
  await expect(banner(page).getByText('Backend chưa cung cấp', { exact: true })).toBeVisible()
  await expect(panel(page).getByText('3 mục', { exact: true })).toBeVisible()
  await expect(panel(page).getByText(missingFallback, { exact: true })).toBeVisible()
  await expectHoldActionsBlocked(page)
})

test('HOLD from POST stays visible when approval is unavailable', async ({ page }) => {
  await session(page)
  let generated = false
  await page.route(`${endpoint}/approval`, route => route.fulfill(generated ? { status: 503 } : missing))
  await page.route(`${endpoint}/generate`, route => {
    generated = true
    return route.fulfill({ json: { intent: pending.intent, status: 'HOLD', hold_reason: 'Provider timeout.' } })
  })
  await page.goto('/tickets/TK-96')
  await panel(page).getByRole('button', { name: 'Tạo bản nháp' }).click()
  await expect(banner(page)).toContainText('Provider timeout.')
  await expect(panel(page).getByText('Backend chưa nêu thông tin cần bổ sung.')).toBeVisible()
  await expect(panel(page).getByText('Backend chưa cung cấp bước tiếp theo.')).toBeVisible()
  await expectHoldActionsBlocked(page)
})

const snippetId = 'SN-PROC-INV-001'
const stepsText = '  Bước 1: Kiểm tra tài liệu. Bước 2: Đối chiếu kết quả.\r\nBước 3: Ghi nhận kết quả.\r\n\r\n'
const warningsText = 'CẢNH BÁO: Điều kiện an toàn.\r\n  Xác nhận trước khi tiếp tục.\r\nCẢNH BÁO: Dừng khi có sai lệch.  '
const procedure = `[snippet_id:${snippetId}]\r\n${stepsText}${warningsText}`
const proceduralMetadata = {
  snippet_id: snippetId,
  exact_model: 'SN-VFD-7500',
  is_whitelisted: true,
  signature_verified: true,
  signature_hash: 'ab'.repeat(32),
  verified_prerequisites: ['firmware >= v2.4.1', 'đã ngắt nguồn hoàn toàn'],
  editable_boundaries: {
    allow_edit_intro_outro: true,
    allow_edit_procedure_body: false,
    allow_edit_warnings: false,
  },
  locked_verbatim_text: `${stepsText}${warningsText}`.trim(),
  verbatim_text_vi: stepsText,
  warnings: ['CẢNH BÁO: Điều kiện an toàn.\r\n  Xác nhận trước khi tiếp tục.', 'CẢNH BÁO: Dừng khi có sai lệch.  '],
}

test('Whitelist keeps Backend metadata through generation, approval, reload and sync', async ({ page }) => {
  await session(page)
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write'])
  let saved: { draft: string; approval_status: string } | undefined
  let primaryMetadata: typeof proceduralMetadata | null = proceduralMetadata
  await page.route(`${endpoint}/approval`, route => route.fulfill(saved ? { json: {
    ...pending, ...saved, procedural_metadata: primaryMetadata, whitelist_verification: proceduralMetadata,
  } } : missing))
  await page.route(`${endpoint}/generate`, route => {
    saved = { draft: procedure, approval_status: 'PENDING' }
    return route.fulfill({ json: { intent: pending.intent, draft: procedure, status: 'COMPLETED', procedural_metadata: proceduralMetadata } })
  })
  let payload: unknown
  await page.route(`${endpoint}/approve`, route => {
    payload = route.request().postDataJSON()
    saved = { draft: procedure, approval_status: 'APPROVED' }
    return route.fulfill({ json: { persisted: true, approval_status: 'APPROVED' } })
  })
  await page.goto('/tickets/TK-96')
  await panel(page).getByRole('button', { name: 'Tạo bản nháp' }).click()
  await expect(panel(page).getByRole('heading', { name: whitelistHeading })).toBeVisible()
  await expect(panel(page).getByText('SongNhat · SUP-05 Whitelist', { exact: true })).toBeVisible()
  await expect(panel(page).getByText(verifiedLabel, { exact: true })).toHaveCSS('color', 'rgb(18, 98, 75)')
  await expect(panel(page).getByText('Được bảo vệ', { exact: true })).toBeVisible()
  const metadata = panel(page).locator('dl[aria-label="Thông tin quy trình"]')
  const copy = metadata.getByRole('button', { name: 'Sao chép mã SHA-256' })
  const fullHash = metadata.getByRole('tooltip', { includeHidden: true })
  const { signature_hash: hash } = proceduralMetadata
  const prerequisites = panel(page).getByRole('region', { name: 'Điều kiện tiên quyết' })
  const editScope = panel(page).getByRole('region', { name: 'Phạm vi chỉnh sửa' })
  async function expectMetadata() {
    await expect(panel(page).getByText(verifiedLabel, { exact: true })).toBeVisible()
    await expect(metadata.getByText(snippetId, { exact: true })).toBeVisible()
    await expect(metadata.getByText(proceduralMetadata.exact_model, { exact: true })).toBeVisible()
    await expect(metadata.getByText(`${hash.slice(0, 10)}…${hash.slice(-8)}`, { exact: true })).toBeVisible()
    await expect(fullHash).toHaveText(hash)
    await expect(prerequisites.getByRole('listitem')).toHaveText(proceduralMetadata.verified_prerequisites)
    await expect(editScope.locator('dd')).toHaveText(['Cho phép chỉnh sửa', 'Khóa chỉnh sửa', 'Khóa chỉnh sửa'])
  }
  await expectMetadata()
  await expect(fullHash).toBeHidden()
  await copy.focus()
  await expect(fullHash).toBeVisible()
  await copy.press('Escape')
  await expect(fullHash).toBeHidden()
  await copy.click()
  await expect(metadata.getByText('Đã sao chép mã SHA-256.')).toBeVisible()
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(hash)
  await expect(panel(page).getByText(`[snippet_id:${snippetId}]`, { exact: true })).toHaveCount(0)
  const locked = panel(page).getByRole('region', { name: 'Các bước quy trình' }).getByRole('list')
  await expect(locked.getByRole('listitem')).toHaveCount(3)
  await expect.poll(() => locked.textContent()).toBe(stepsText)
  expect(await locked.evaluate(element => element instanceof HTMLElement && element.isContentEditable)).toBe(false)
  const warningPanel = panel(page).getByRole('region', { name: 'Cảnh báo bắt buộc' })
  await expect(warningPanel).toHaveCSS('background-color', 'rgb(255, 241, 243)')
  await expect.poll(() => warningPanel.locator('pre').textContent()).toBe(warningsText)
  await expect(panel(page).getByLabel('Nội dung phản hồi khách hàng')).toHaveCount(0)
  await panel(page).getByRole('button', { name: 'Phê duyệt', exact: true }).click()
  await expect(panel(page).getByRole('status')).toHaveText('Đã duyệt')
  expect(payload).toEqual({ draft: procedure })
  await expectMetadata()
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  primaryMetadata = null
  await page.reload()
  await expectMetadata()
  await copy.hover()
  await expect(fullHash).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  await panel(page).getByRole('button', { name: 'Đồng bộ vòng đời' }).click()
  await expectMetadata()
  await expect.poll(() => warningPanel.locator('pre').textContent()).toBe(warningsText)
  expect(await locked.evaluate(element => element instanceof HTMLElement && element.isContentEditable)).toBe(false)
})

test('marker alone is unverified and untrusted model provenance cannot grant the signed label', async ({ page }) => {
  await session(page)
  let model: string | undefined
  const freeForm = '  Nội dung quy trình ở dạng văn bản.\r\n'
  const draft = `[snippet_id:${snippetId}]\r\n${freeForm}${warningsText}`
  await page.route(`${endpoint}/approval`, route => route.fulfill({ json: { ...pending, draft, model_version: model } }))
  await page.goto('/tickets/TK-96')
  await expect(panel(page).getByText(unverifiedLabel, { exact: true })).toBeVisible()
  await expect.poll(() => panel(page).getByRole('region', { name: 'Các bước quy trình' }).locator('pre').textContent()).toBe(freeForm)
  await expect(panel(page).getByRole('button', { name: 'Phê duyệt', exact: true })).toBeDisabled()
  await expect(panel(page).getByText(verifiedLabel, { exact: true })).toHaveCount(0)
  model = 'songnhat-copilot-v2.1-whitelist'
  await page.reload()
  await expect(panel(page).getByText(unverifiedLabel, { exact: true })).toBeVisible()
  await expect(panel(page).getByRole('button', { name: 'Phê duyệt', exact: true })).toBeDisabled()
  model = 'gemini-2.5-flash'
  await page.reload()
  await expect(panel(page).getByLabel('Nội dung phản hồi khách hàng')).toBeEditable()
  await expect(panel(page).getByText(verifiedLabel, { exact: true })).toHaveCount(0)
})

test('Whitelist rechecks Backend verification before sending approval', async ({ page }) => {
  await session(page)
  let signatureVerified = true
  let approvals = 0
  await page.route(`${endpoint}/approval`, route => route.fulfill({ json: {
    ...pending, draft: procedure, model_version: 'songnhat-copilot-v2.1-whitelist',
    procedural_metadata: { ...proceduralMetadata, signature_verified: signatureVerified },
  } }))
  await page.route(`${endpoint}/approve`, route => { approvals++; return route.abort() })
  await page.goto('/tickets/TK-96')
  await expect(panel(page).getByText(verifiedLabel, { exact: true })).toBeVisible()
  signatureVerified = false
  const approve = panel(page).getByRole('button', { name: 'Phê duyệt', exact: true })
  await approve.click()
  await expect(panel(page).getByRole('alert')).toContainText('Quy trình từ Backend đã thay đổi. Vui lòng đồng bộ trước khi gửi xét duyệt.')
  expect(approvals).toBe(0)
  await panel(page).getByRole('button', { name: 'Đồng bộ vòng đời' }).click()
  await expect(panel(page).getByText(unverifiedLabel, { exact: true })).toBeVisible()
  await expect(approve).toBeDisabled()
})

test('Whitelist integrity guard blocks changed content before any review request', async ({ page }) => {
  const token = 'test-token'
  let requests = 0
  await page.route(`${endpoint}/**`, route => { requests++; return route.abort() })
  await page.goto('/login')
  const message = await page.evaluate(async ({ ticketId, token, procedure }) => {
    const modulePath = '/src/services/copilotService.ts'
    const { reviewCopilot } = await import(modulePath)
    const current = {
      status: 'COMPLETED', intent: 'TECHNICAL_ESCALATION', approval_status: 'PENDING',
      draft: procedure, model_version: 'songnhat-copilot-v2.1-whitelist',
    }
    try {
      await reviewCopilot({ backendId: ticketId }, token, current, 'approve', procedure.trimEnd(), '')
      return 'Review succeeded'
    } catch (error) {
      return (error as Error).message
    }
  }, { ticketId: ticket.id, token, procedure })
  expect(message).toContain('phải giữ nguyên từng ký tự')
  expect(requests).toBe(0)
})

test('an ordinary draft retains expiry, invalidation, HTTP 409 and reapproval', async ({ page }) => {
  await session(page)
  let saved = {
    ...pending, approval_status: 'APPROVED', outcome_status: 'approved',
    approval_expires_at: new Date(Date.now() + 3_600_000).toISOString(),
    invalidation_reason: null as string | null,
  }
  await page.route(`${endpoint}/approval`, route => route.fulfill({ json: saved }))
  await page.route(`${endpoint}/export`, route => {
    saved = { ...saved, invalidation_reason: 'Nguồn trích dẫn đã bị thu hồi.' }
    return route.fulfill({ status: 409, json: { detail: 'Nguồn trích dẫn đã bị thu hồi.' } })
  })
  await page.route(`${endpoint}/approve`, route => {
    expect(route.request().postDataJSON()).toEqual({ draft: 'Bản nháp đã kiểm tra lại' })
    saved = {
      ...saved, draft: 'Bản nháp đã kiểm tra lại', invalidation_reason: null,
      approval_expires_at: new Date(Date.now() + 7_200_000).toISOString(),
    }
    return route.fulfill({ json: { persisted: true, approval_status: 'APPROVED' } })
  })
  await page.goto('/tickets/TK-96')
  const exportButton = panel(page).getByRole('button', { name: 'Xuất PDF' })
  await exportButton.click()
  await expect(panel(page).getByRole('alert')).toContainText('Phê duyệt bị vô hiệu hóa')
  await expect(exportButton).toBeDisabled()

  saved = { ...saved, invalidation_reason: null, approval_expires_at: new Date(Date.now() - 3_600_000).toISOString() }
  await page.reload()
  await expect(panel(page).getByRole('alert')).toContainText('Phê duyệt đã hết hạn')
  await expect(exportButton).toBeDisabled()
  await panel(page).getByLabel('Nội dung phản hồi khách hàng').fill('Bản nháp đã kiểm tra lại')
  await panel(page).getByRole('button', { name: 'Duyệt lại' }).click()
  await expect(exportButton).toBeEnabled()
})

test('an ordinary draft records outcome evidence via the existing lifecycle API', async ({ page }) => {
  await session(page)
  const evidence = { actor: 'Kỹ sư CRM', timestamp: new Date('2026-12-11T03:00:00Z').toISOString(), evidence_source: 'Biên bản CRM-96' }
  let recorded = false
  await page.route(`${endpoint}/approval`, route => route.fulfill({ json: {
    ...pending, approval_status: 'APPROVED', outcome_status: recorded ? 'action_reported' : 'exported',
  } }))
  await page.route(`${endpoint}/outcome`, route => {
    if (route.request().method() === 'PATCH') {
      expect(route.request().postDataJSON()).toMatchObject({
        outcome_status: 'action_reported', actor: evidence.actor, evidence_source: evidence.evidence_source,
      })
      recorded = true
    }
    return route.fulfill({ json: { outcome_status: 'action_reported', outcome_evidence: evidence } })
  })
  await page.goto('/tickets/TK-96')
  await panel(page).getByLabel('Cập nhật kết quả').selectOption('action_reported')
  const save = panel(page).getByRole('button', { name: 'Lưu kết quả' })
  await expect(save).toBeDisabled()
  await panel(page).getByLabel('Người ghi nhận').fill(evidence.actor)
  await panel(page).getByLabel('Ngày và giờ chứng cứ').fill('2026-12-11T10:00')
  await panel(page).getByLabel('Nguồn chứng cứ').fill(evidence.evidence_source)
  await save.click()
  await expect(panel(page).getByText('Đã báo cáo thực hiện', { exact: true })).toBeVisible()
  await expect(panel(page).getByText(`Nguồn chứng cứ: ${evidence.evidence_source}`)).toBeVisible()
})
