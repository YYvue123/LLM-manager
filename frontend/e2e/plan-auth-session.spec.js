import { test, expect } from '@playwright/test'
import { login } from './helpers.js'

test.describe('认证、会话与全局导航', () => {
  test('测试计划认证与会话流程可用', async ({ page }) => {
    // 1. 打开 /login，输入 admin 与错误密码，点击登录。
    await page.goto('/login')
    await page.locator('input[autocomplete="username"]').fill('admin')
    await page.locator('input[autocomplete="current-password"]').fill('wrong-password')
    await page.locator('.login-btn').click()
    await expect(page).toHaveURL(/\/login$/)
    await expect(page.locator('.login-box')).toBeVisible()
    await expect(page.locator('.main-layout')).toHaveCount(0)

    // 1. 打开 /login，输入用户名 admin、密码 admin123，保持“记住我”默认勾选后点击登录。
    await login(page)
    await expect(page).toHaveURL(/\/dashboard$/)
    await expect(page.locator('.main-layout')).toBeVisible()
    await expect(page.locator('.username')).toContainText('admin')
    const storage = await page.context().storageState()
    const appOrigin = storage.origins.find((origin) => origin.origin.includes('localhost:5173'))
    expect(appOrigin?.localStorage.some((item) => item.name === 'llm_token' && item.value)).toBeTruthy()

    // 2. 登录用户访问 /login 自动回到仪表盘并可退出。
    await page.goto('/login')
    await expect(page).toHaveURL(/\/dashboard$/)
    await page.locator('.user-trigger').click()
    await page.locator('.el-dropdown-menu__item').filter({ hasText: /退出|登出|注销|./ }).last().click()
    await expect(page).toHaveURL(/\/login$/)
    await expect(page.locator('.login-box')).toBeVisible()

    // 3. 打开 /login，取消“记住我”，输入 admin/admin123 并登录。
    await page.goto('/login')
    await page.getByText('记住我').click()
    await page.locator('input[autocomplete="username"]').fill('admin')
    await page.locator('input[autocomplete="current-password"]').fill('admin123')
    await Promise.all([
      page.waitForURL('**/dashboard', { timeout: 15_000 }),
      page.locator('.login-btn').click()
    ])
    await expect(page.locator('.main-layout')).toBeVisible()
    const sessionStorageState = await page.context().storageState()
    const sessionOrigin = sessionStorageState.origins.find((origin) => origin.origin.includes('localhost:5173'))
    expect(sessionOrigin?.localStorage.some((item) => item.name === 'llm_token')).toBeFalsy()
    await page.reload()
    await expect(page.locator('.main-layout')).toBeVisible()

    // 4. 登录后访问 /not-a-real-page，点击返回首页按钮。
    await page.goto('/not-a-real-page')
    await expect(page.getByText(/页面不存在|404|不存在/).first()).toBeVisible()
    await page.getByRole('button', { name: /返回首页|首页/ }).click()
    await expect(page).toHaveURL(/\/dashboard$/)

    // 5. 未登录访问受保护路由会带 redirect 返回登录页。
    await page.locator('.user-trigger').click()
    await page.locator('.el-dropdown-menu__item').filter({ hasText: /退出|登出|注销|./ }).last().click()
    await expect(page).toHaveURL(/\/login$/)
    await page.goto('/datasets')
    await expect(page).toHaveURL(/\/login\?redirect=\/datasets$/)
    await expect(page.locator('.login-box')).toBeVisible()
  })
})
