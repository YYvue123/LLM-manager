import { test, expect } from '@playwright/test'
import { login } from './helpers.js'

test.describe('用户、个人中心、通知、审计与错误处理', () => {
  test('管理页面、个人资料和 API 错误处理基础可用', async ({ page }) => {
    // 1. 用户列表查询、创建、编辑与删除入口。
    await login(page)
    await page.goto('/users')
    await expect(page.locator('.el-table, .empty-state').first()).toBeVisible()
    await expect(page.getByRole('button', { name: /查询|新增|新建/ }).first()).toBeVisible()

    // 2. 普通资料页可打开并包含资料和密码区域。
    await page.goto('/profile')
    await expect(page.locator('.profile-page, .el-card').first()).toBeVisible()
    await expect(page.locator('label').filter({ hasText: /用户名|昵称|手机号|邮箱|原密码|新密码/ }).first()).toBeVisible()
    await expect(page.getByText('推理 API Key')).toBeVisible()

    // 3. 通知管理与审计查询入口。
    await page.goto('/notifications')
    await expect(page.locator('.el-table, .empty-state').first()).toBeVisible()
    await expect(page.getByRole('button', { name: /发送|查询/ }).first()).toBeVisible()
    await page.goto('/audit')
    await expect(page.locator('.el-table, .empty-state').first()).toBeVisible()
    await expect(page.getByRole('button', { name: /查询/ }).first()).toBeVisible()

    // 4. API 403 权限错误有可理解反馈。
    await page.route('**/api/users?**', (route) =>
      route.fulfill({ status: 403, contentType: 'application/json', body: JSON.stringify({ detail: '权限不足' }) })
    )
    await page.goto('/users')
    await expect(page.locator('.main-layout')).toBeVisible()
    await expect(page.getByText(/权限不足/).first()).toBeVisible()
    await page.unroute('**/api/users?**')

    // 5. 列表页 API 500 错误处理。
    await page.route('**/api/datasets?**', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: '测试用服务器错误' }) })
    )
    await page.goto('/datasets')
    await expect(page.locator('.main-layout')).toBeVisible()
    await expect(page.locator('.el-table, .empty-state').first()).toBeVisible()
    await expect(page.getByText(/测试用服务器错误/).first()).toBeVisible()
    await page.unroute('**/api/datasets?**')

    // 6. API 401 自动回登录页。
    await page.route('**/api/dashboard/stats', (route) =>
      route.fulfill({ status: 401, contentType: 'application/json', body: JSON.stringify({ detail: 'Unauthorized' }) })
    )
    await page.goto('/dashboard')
    await expect(page.locator('.login-box')).toBeVisible()
  })
})
