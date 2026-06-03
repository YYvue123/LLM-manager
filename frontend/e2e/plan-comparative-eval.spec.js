import { test, expect } from '@playwright/test'
import { login } from './helpers.js'

test.describe('人工对比评估与远程 LLM 配置', () => {
  test('对比评估列表、创建弹窗、远程配置和工作台入口可用', async ({ page }) => {
    // 1. 对比评估任务列表筛选、刷新和删除入口可见。
    await login(page)
    await page.goto('/comparative-eval')
    await expect(page.locator('.el-table, .empty-state').first()).toBeVisible()
    await expect(page.getByRole('button', { name: /筛选|刷新|新建|远程/ }).first()).toBeVisible()

    // 2. 新建对比评估任务表单包含远程基线和平台模型选择。
    await page.getByRole('button', { name: /新建|新建对比评估任务/ }).first().click()
    await expect(page.getByRole('dialog', { name: /新建对比评估任务/ })).toBeVisible()
    await expect(page.locator('label').filter({ hasText: /名称|评估数据集|基线来源|待评估微调模型|Prompt/ }).first()).toBeVisible()
    await page.keyboard.press('Escape')

    // 3. 远程 OpenAI 兼容配置入口可打开。
    const remoteButton = page.getByRole('button', { name: /远程|配置/ }).first()
    if (await remoteButton.count()) {
      await remoteButton.click()
      await expect(page.getByRole('dialog', { name: /远程模型配置|OpenAI/ })).toBeVisible()
      await expect(page.getByRole('button', { name: /新建配置|刷新/ }).first()).toBeVisible()
      await page.keyboard.press('Escape')
    }

    // 4. 如果列表已有演示任务，工作台可打开并显示样本/报告区域。
    const workspace = page.getByRole('button', { name: /工作台/ }).first()
    if (await workspace.count()) {
      await workspace.click()
      await expect(page).toHaveURL(/\/comparative-eval\/.+/)
      await expect(page.locator('.el-card, .el-table, .page-title').first()).toBeVisible()
    }
  })
})
