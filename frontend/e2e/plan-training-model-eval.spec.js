import { test, expect } from '@playwright/test'
import { login } from './helpers.js'

test.describe('训练任务、微调模型与自动化模型评估', () => {
  test('训练、模型、评估核心入口和表单校验可用', async ({ page }) => {
    // 1. 创建基础模型训练任务入口与训练参数区域可见。
    await login(page)
    await page.goto('/tasks')
    await expect(page.locator('.el-table, .empty-state').first()).toBeVisible()
    const createTask = page.getByRole('button', { name: /创建训练任务|创建任务|新建/ }).first()
    await expect(createTask).toBeVisible()
    await createTask.click()
    await expect(page.getByRole('heading', { name: /创建训练任务/ })).toBeVisible()
    await expect(page.locator('label').filter({ hasText: /任务名称|训练源|数据集|GPU|训练参数/ }).first()).toBeVisible()
    await page.getByRole('button', { name: /下一步/ }).click()
    await expect(page.locator('.el-form-item__error, .el-message').first()).toBeVisible()
    await page.getByRole('button', { name: /返回列表|取消/ }).first().click()

    // 2. 微调模型列表、详情/部署/推理/评估入口根据数据状态可见。
    await page.goto('/models')
    await expect(page.locator('.el-table, .empty-state').first()).toBeVisible()
    const modelActions = page.getByRole('button', { name: /查看|部署|推理测试|发起评估|下载|删除/ })
    if (await modelActions.count()) {
      await expect(modelActions.first()).toBeVisible()
    }

    // 3. 从评估列表发起模型评估，验证必填项校验。
    await page.goto('/evaluations')
    await expect(page.locator('.el-table, .empty-state').first()).toBeVisible()
    await page.getByRole('button', { name: /发起评估/ }).first().click()
    await expect(page.getByRole('dialog').or(page.locator('.el-drawer')).first()).toBeVisible()
    await expect(page.locator('label').filter({ hasText: /评估目标|评估集|Prompt|答案字段|计算指标/ }).first()).toBeVisible()
    await page.getByRole('button', { name: /确定|创建|提交/ }).last().click()
    await expect(page.locator('.el-form-item__error, .el-message').first()).toBeVisible()
  })
})
