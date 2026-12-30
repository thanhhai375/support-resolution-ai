import { expect, test } from '@playwright/test'

for (const width of [390, 1440]) {
  test(`login has no public registration entry at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 844 })
    await page.goto('/login')
    await expect(page.getByRole('heading', { name: 'Đăng nhập hệ thống' })).toBeVisible()
    await expect(page.locator('a[href*="/register"]')).toHaveCount(0)
    await expect(page.getByText('Đăng ký tài khoản')).toHaveCount(0)
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    await page.screenshot({ path: testInfo.outputPath('login.png'), fullPage: true })
  })
}

for (const path of ['/register', '/register?next=/dashboard', '/register/']) {
  test(`${path} replaces the public form with login without creating an account or session`, async ({ page }) => {
    let requests = 0
    await page.route('**/api/auth/register**', route => { requests++; return route.abort() })
    await page.goto('/login?previous=1')
    await expect(page.getByRole('heading', { name: 'Đăng nhập hệ thống' })).toBeVisible()
    const length = await page.evaluate(() => history.length)
    await page.goto(path)
    await expect(page).toHaveURL('/login')
    await expect(page.getByRole('heading', { name: 'Đăng nhập hệ thống' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Đăng nhập', exact: true })).toBeEnabled()
    await expect(page.getByRole('heading', { name: 'Tạo tài khoản mới' })).toHaveCount(0)
    await expect(page.getByLabel('Xác nhận mật khẩu')).toHaveCount(0)
    await expect(page.getByLabel('Tôi đồng ý với Điều khoản sử dụng')).toHaveCount(0)
    await expect(page.getByText('Đăng ký thành công')).toHaveCount(0)
    expect(await page.evaluate(() => sessionStorage.getItem('access_token') ?? localStorage.getItem('access_token'))).toBeNull()
    expect(await page.evaluate(() => history.length)).toBe(length + 1)
    expect(requests).toBe(0)
  })
}
