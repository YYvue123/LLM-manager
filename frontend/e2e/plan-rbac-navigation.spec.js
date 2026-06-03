import { test, expect } from '@playwright/test'
import { expectHealthyPage, login } from './helpers.js'

const protectedPages = [
  '/dashboard',
  '/datasets',
  '/base-models',
  '/tasks',
  '/experiments',
  '/models',
  '/evaluations',
  '/comparative-eval',
  '/capabilities',
  '/scenarios',
  '/schedule',
  '/compute-nodes',
  '/system-monitor',
  '/notifications',
  '/permissions',
  '/audit',
  '/profile',
  '/users'
]

test.describe('RBAC 权限与全局导航', () => {
  test('管理员主菜单页面加载健康且关键管理入口可见', async ({ page }) => {
    // 1. 以 admin 登录，打开侧边栏和各管理页面。
    await login(page)

    // 2. 所有主菜单页面加载健康且无 4xx/5xx API 响应。
    for (const path of protectedPages) {
      await expectHealthyPage(page, path)
      await expect(page).toHaveTitle(/LLM 微调平台/)
    }

    // 3. 管理员拥有全部菜单和管理操作入口。
    await page.goto('/users')
    await expect(page.getByRole('button', { name: /新增|新建|添加/ }).first()).toBeVisible()
    await page.goto('/permissions')
    await expect(page.locator('.el-card, .el-tree, .el-checkbox-group').first()).toBeVisible()
    await page.goto('/notifications')
    await expect(page.getByRole('button', { name: /发送|新增|新建/ }).first()).toBeVisible()
  })
})
