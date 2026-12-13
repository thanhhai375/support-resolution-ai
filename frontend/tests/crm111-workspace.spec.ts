import { expect, test, type Page } from '@playwright/test'

const layouts = [
  { name: 'ticket-list', path: '/tickets', heading: 'Danh sách ticket', ready: 'TK-1111' },
  { name: 'ticket-detail', path: '/tickets/TK-1111', heading: 'Động cơ ghi nhận nhiệt độ bất thường', ready: 'Lịch sử trao đổi' },
  { name: 'knowledge-base', path: '/knowledge-base', heading: 'Kho tri thức kỹ thuật', ready: 'Kiểm tra nhật ký vận hành' },
  { name: 'analytics', path: '/analytics', heading: 'Báo cáo & Thống kê', ready: 'Hiệu quả hỗ trợ AI' },
  { name: 'ai-settings', path: '/ai-settings', heading: 'Cài đặt AI', ready: 'copilot-test-v2' },
  { name: 'user-management', path: '/user-management', heading: 'Quản lý người dùng', ready: 'Lê Minh' },
] as const

const email = 'admin-crm111@example.test'
const staff = [
  { id: 'admin', email, full_name: 'Nguyễn Thanh Tùng', role: 'ADMIN' },
  { id: 'engineer', email: 'ky-su@example.test', full_name: 'Lê Minh', role: 'ENGINEER' },
  { id: 'manager', email: 'quan-ly@example.test', full_name: 'Trần Bình', role: 'MANAGER' },
  { id: 'staff', email: 'ho-tro@example.test', full_name: 'Nguyễn An', role: 'STAFF' },
]
const samples = [
  'Động cơ ghi nhận nhiệt độ bất thường', 'Đọc nhật ký lỗi biến tần', 'Yêu cầu tài liệu bảo dưỡng',
  'Kiểm tra thông số định mức', 'Đối chiếu nhãn thiết bị', 'Cập nhật thông tin bảo hành',
  'Xem lịch sử kiểm tra', 'Tra cứu tài liệu sản phẩm', 'Xác minh phiên bản thiết bị',
]
const ticket = {
  id: 'crm111-ticket-1', ticket_number: 'TK-1111', subject: samples[0], description: 'Khách hàng ghi nhận nhiệt độ tăng trong quá trình vận hành. Cần đối chiếu nhật ký bảo dưỡng và xác minh thông tin thiết bị.',
  product_id: 'motors', customer_name: 'Nguyễn An', assigned_to: 'Lê Minh', serial_number: 'MTR-22035',
  priority: 'CRITICAL', status: 'PENDING_REVIEW', is_hazard_escalated: true,
  hazard_reason: 'Cần xác minh tình trạng an toàn trước khi tiếp tục vận hành.',
  responseTimeMinutes: 18, created_at: '2026-12-12T01:00:00Z',
}
const tickets = [ticket, ...samples.slice(1).map((subject, index) => ({
  ...ticket, id: `crm111-ticket-${index + 2}`, ticket_number: `TK-${1112 + index}`, subject,
  created_at: new Date(Date.parse(ticket.created_at) - (index + 1) * 56_000_000).toISOString(),
  product_id: index % 2 ? 'motors' : 'drives', priority: 'MEDIUM',
  status: index % 3 ? 'RESOLVED' : 'PROCESSING', is_hazard_escalated: false,
}))]
const passages = ['Kiểm tra nhật ký vận hành', 'Thông số nhận diện thiết bị', 'Sổ tay bảo trì', 'Đối chiếu phiên bản tài liệu'].map((section, index) => ({
  id: `passage-${index}`, is_approved: true, product_code: index % 2 ? 'DRIVES' : 'MOTORS',
  passage_content: 'Đoạn trích phục vụ đối chiếu thông tin thiết bị, tài liệu bảo trì và phiên bản hồ sơ đã lưu.',
  citation: { document_title: 'Hồ sơ kỹ thuật', document_code: `DOC-11${index}`, page_number: index + 12, section, version: 'REV 02' },
}))

async function mockWorkspace(page: Page, role = 'ADMIN') {
  await page.clock.setFixedTime(new Date('2026-12-12T03:00:00Z'))
  const claims = Buffer.from(JSON.stringify({ sub: email, exp: Date.parse('2026-12-13T03:00:00Z') / 1000 })).toString('base64url')
  await page.addInitScript(token => localStorage.setItem('access_token', token), `e30.${claims}.test`)
  await page.route('**/api/auth/me', route => route.fulfill({ json: { ...staff[0], role } }))
  await page.route('**/api/v1/dashboard/summary', route => route.fulfill({ status: 404 }))
  await page.route('**/api/v1/admin/dashboard/kpis', route => route.fulfill({ json: {
    useful_assistance_rate: 80, escalation_rate: 20, total_packages: 5, useful_packages: 4, escalated_packages: 1, total_tickets: tickets.length,
  } }))
  await page.route('**/api/tickets?*', route => {
    const category = new URL(route.request().url()).searchParams.get('category_id')
    return route.fulfill({ json: category ? { total: category === 'inspection' ? 5 : 4 } : { items: tickets, total: tickets.length } })
  })
  await page.route('**/api/tickets/options', route => route.fulfill({ json: {
    products: [{ id: 'motors', name: 'Động cơ (Motors)' }, { id: 'drives', name: 'Biến tần (Drives)' }],
    categories: [{ id: 'inspection', name: 'Kiểm tra thiết bị' }, { id: 'documents', name: 'Yêu cầu tài liệu' }],
  } }))
  await page.route('**/api/tickets/crm111-ticket-1', route => route.fulfill({ json: ticket }))
  await page.route('**/api/tickets/crm111-ticket-1/notes', route => route.fulfill({ json: [{ id: 'note-1', author: 'Lê Minh', content: 'Đã tiếp nhận thông tin. Cần xác minh số sê-ri và thời điểm ghi nhận.', createdAt: '2026-12-12T01:25:00Z' }] }))
  await page.route('**/api/tickets/crm111-ticket-1/copilot/approval', route => route.fulfill({ json: {
    intent: 'DOCUMENT_REQUEST', draft: 'Đã tiếp nhận yêu cầu. Vui lòng cung cấp hồ sơ thiết bị để đối chiếu.',
    status: 'COMPLETED', approval_status: 'PENDING',
    citations: [{ ...passages[0].citation, passage_id: 'passage-0', content_snippet: passages[0].passage_content }],
  } }))
  await page.route('**/api/knowledge/passages?*', route => {
    const params = new URL(route.request().url()).searchParams
    const product = params.get('product')?.toUpperCase()
    const keyword = params.get('q')?.toLowerCase()
    const items = passages.filter(item => (!product || item.product_code === product) &&
      (!keyword || item.citation.document_code.toLowerCase().includes(keyword) || item.citation.section.toLowerCase().includes(keyword)))
    return route.fulfill({ json: { total: items.length, items: items.slice(0, Number(params.get('size'))) } })
  })
  await page.route('**/api/copilot/settings', route => route.fulfill({ json: { model_version: 'copilot-test-v2', max_input_tokens: 4096, max_output_tokens: 1024 } }))
  await page.route('**/api/auth/users', route => route.fulfill({ json: staff }))
  await page.route('**/api/auth/revocations', route => route.fulfill({ json: { users: [{ target_type: 'user', target_id: staff[3].email }] } }))
}

for (const width of [390, 768, 1280, 1440, 1920]) {
  for (const screen of layouts) {
    test(`${screen.name} at ${width}px`, async ({ page }, testInfo) => {
      const height = width === 390 ? 844 : 940
      await page.setViewportSize({ width, height })
      await page.emulateMedia({ reducedMotion: 'reduce' })
      await mockWorkspace(page)
      const errors: string[] = []
      page.on('pageerror', error => errors.push(error.message))
      page.on('console', message => {
        if (message.type() === 'error' && !message.text().startsWith('Failed to load resource:')) errors.push(message.text())
      })
      page.on('requestfailed', request => {
        if (new URL(request.url()).origin === new URL(page.url()).origin && request.failure()?.errorText !== 'net::ERR_ABORTED') {
          errors.push(`${request.url()} ${request.failure()?.errorText}`)
        }
      })
      page.on('response', response => {
        const { origin, pathname: path } = new URL(response.url())
        if (origin === new URL(page.url()).origin && response.status() >= 400 && !(path === '/api/v1/dashboard/summary' && response.status() === 404)) {
          errors.push(`${path} HTTP ${response.status()}`)
        }
      })
      await page.goto(screen.path)
      await expect(page.getByRole('main').getByRole('heading', { name: screen.heading, exact: true })).toBeVisible()
      await expect(page.getByRole('main').getByText(screen.ready, { exact: true }).first()).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
      if (screen.name === 'analytics') {
        const legend = page.locator('.analytics-resolution-legend')
        expect((await legend.boundingBox())!.width).toBeGreaterThan(90)
      }
      await page.screenshot({ path: testInfo.outputPath(`${screen.name}.png`), fullPage: true, animations: 'disabled' })
      async function captureDialog(name: string) {
        const dialog = page.getByRole('dialog')
        await expect(dialog).toBeVisible()
        const bounds = await dialog.boundingBox()
        expect(bounds!.width).toBeLessThan(width)
        expect(bounds!.height).toBeLessThan(height)
        await page.screenshot({ path: testInfo.outputPath(name), animations: 'disabled' })
        await page.keyboard.press('Escape')
        await expect(dialog).not.toBeVisible()
      }
      if (width === 390 && screen.name === 'ticket-list') {
        await page.getByRole('button', { name: 'Tạo ticket', exact: true }).click()
        await captureDialog('create-ticket.png')
      }
      if ((width === 390 || width === 1440) && screen.name === 'knowledge-base') {
        await page.getByRole('button', { name: 'Xem nguồn DOC-110' }).click()
        await expect(page.getByRole('dialog')).toContainText('Trang 12')
        await captureDialog('source-viewer.png')
      }
      if ((width === 390 || width === 1440) && screen.name === 'user-management') {
        await page.getByRole('button', { name: 'Vô hiệu hóa tài khoản Lê Minh' }).click()
        await expect(page.getByRole('dialog')).toContainText('ky-su@example.test')
        await captureDialog('account-confirmation.png')
      }
      expect(errors).toEqual([])
    })
  }
}

test('ticket detail keeps badges read-only and pins the context when it fits', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1080 })
  await mockWorkspace(page)
  await page.goto('/tickets/TK-1111')
  const badges = page.locator('.ticket-record-badges')
  await expect(badges.getByText('Khẩn cấp')).toHaveCSS('background-color', 'rgb(255, 240, 241)')
  await expect(badges.getByText('Khẩn cấp')).toHaveCSS('font-size', '14px')
  await expect(badges.getByRole('combobox')).toHaveCount(0)
  const dropdown = page.getByRole('combobox', { name: 'Mức ưu tiên' })
  await expect(dropdown).toHaveCSS('height', '44px')
  const context = page.getByRole('complementary', { name: 'Thông tin và xác minh ticket' })
  await expect(context).toHaveCSS('position', 'sticky')
  await page.setViewportSize({ width: 768, height: 900 })
  await expect(context).toHaveCSS('position', 'static')
})

test('footer stays below the visible AI settings page without covering content', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 940 })
  await mockWorkspace(page)
  await page.goto('/ai-settings')
  await expect(page.getByText('copilot-test-v2')).toBeVisible()
  const footer = page.locator('.page-footer')
  await expect(footer).toBeVisible()
  await expect(footer).not.toHaveCSS('position', 'fixed')
  const bounds = await footer.boundingBox()
  expect(bounds!.y).toBeGreaterThan(850)
})

test('ticket and knowledge controls preserve filtering and navigation', async ({ page }) => {
  await mockWorkspace(page)
  await page.goto('/tickets')
  await expect(page.getByRole('row')).toHaveCount(8)
  await page.getByRole('button', { name: 'Trang sau', exact: true }).click()
  await expect(page.getByRole('row')).toHaveCount(3)
  await page.getByLabel('Lọc trạng thái').selectOption('SAFETY_ALERT')
  await expect(page.getByRole('row')).toHaveCount(2)
  await expect(page.locator('tr.ticket-row-danger')).toHaveCount(1)
  await page.getByRole('button', { name: 'TK-1111', exact: true }).click()
  await expect(page).toHaveURL('/tickets/TK-1111')

  await page.getByRole('link', { name: 'Knowledge Base' }).click()
  await page.getByRole('button', { name: /Biến tần \(Drives\)/ }).click()
  await expect(page.getByRole('article')).toHaveCount(2)
  await page.getByRole('searchbox', { name: 'Tìm đoạn trích' }).fill('DOC-111')
  await expect(page.getByRole('article')).toHaveCount(1)
  await expect(page.getByRole('button', { name: 'Xem nguồn DOC-111' })).toBeVisible()
})

for (const role of ['STAFF', 'ENGINEER', 'MANAGER', 'ADMIN']) {
  test(`workspace access for ${role}`, async ({ page }) => {
    test.setTimeout(60_000)
    await mockWorkspace(page, role)
    const canManage = role === 'MANAGER' || role === 'ADMIN'
    await page.goto('/tickets')
    await expect(page.getByRole('heading', { name: 'Danh sách ticket' })).toBeVisible()
    await page.getByRole('button', { name: 'TK-1111', exact: true }).click()
    await expect(page).toHaveURL('/tickets/TK-1111')
    await page.getByRole('link', { name: 'Knowledge Base' }).click()
    await expect(page.getByRole('heading', { name: 'Kho tri thức kỹ thuật' })).toBeVisible()
    for (const [path, name, allowed] of [
      ['/analytics', 'Analytics', canManage],
      ['/ai-settings', 'AI Settings', canManage],
      ['/user-management', 'User Management', role === 'ADMIN'],
    ] as const) {
      const link = page.getByRole('navigation').getByRole('link', { name, exact: true })
      if (allowed) {
        await link.click()
        const screen = layouts.find(item => item.path === path)
        await expect(page).toHaveURL(path)
        await expect(page.getByRole('main').getByRole('heading', { name: screen?.heading, exact: true })).toBeVisible()
      } else {
        await expect(link).toHaveCount(0)
        await page.goto(path)
        await expect(page).toHaveURL('/dashboard')
        await expect(page.getByText('Không có quyền truy cập trang này.')).toBeVisible()
      }
    }
  })
}
