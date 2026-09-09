import { test, expect } from '@playwright/test'
import { login } from './helpers.js'

test.describe('模型调度、语义路由与算力节点', () => {
  test('模型调度、语义路由规则和算力节点入口可用', async ({ page }) => {
    // 1. 能力调度候选模型筛选。
    await login(page)
    await page.goto('/schedule')
    await expect(page.locator('.el-card, .el-table').first()).toBeVisible()
    await expect(page.getByRole('button', { name: /调度|路由|调用模型/ }).first()).toBeVisible()

    const routeTab = page.getByRole('tab', { name: '关键词路由' })
    if (await routeTab.count()) {
      await routeTab.click()
    }

    // 2. 语义路由规则 CRUD 与模型链维护入口。
    const addRule = page.getByRole('button', { name: /添加规则|新增规则|添加/ }).first()
    if (await addRule.count()) {
      await addRule.click()
      await expect(page.getByRole('dialog', { name: /规则/ })).toBeVisible()
      await expect(page.locator('label').filter({ hasText: /规则名称|关键词|模型链|排序/ }).first()).toBeVisible()
      await page.keyboard.press('Escape')
    }

    // 3. 算力节点 CRUD、详情和统计入口。
    await page.goto('/compute-nodes')
    await expect(page.locator('.el-table, .empty-state').first()).toBeVisible()
    await expect(page.getByRole('button', { name: /新增|添加|注册/ }).first()).toBeVisible()
    await page.getByRole('button', { name: /新增|添加|注册/ }).first().click()
    await expect(page.getByRole('dialog')).toBeVisible()
    await expect(page.locator('label').filter({ hasText: /名称|Host|端口|厂商|卡数|状态/ }).first()).toBeVisible()
  })
})
