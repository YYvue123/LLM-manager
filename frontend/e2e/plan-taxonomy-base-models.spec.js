import { test, expect } from '@playwright/test'
import { login } from './helpers.js'

test.describe('基础模型、能力分类与业务场景', () => {
  test('分类、场景和基础模型管理页面关键 CRUD 入口可用', async ({ page }) => {
    // 1. 访问 /capabilities，验证能力分类 CRUD 入口。
    await login(page)
    await page.goto('/capabilities')
    await expect(page.locator('.el-table, .empty-state').first()).toBeVisible()
    await expect(page.getByRole('button', { name: /添加能力|新增|添加/ }).first()).toBeVisible()
    await page.getByRole('button', { name: /添加能力|新增|添加/ }).first().click()
    await expect(page.getByRole('dialog')).toBeVisible()
    await expect(page.locator('label').filter({ hasText: /Code|名称|排序/ }).first()).toBeVisible()
    await page.keyboard.press('Escape')

    // 2. 访问 /scenarios，验证业务场景 CRUD 入口。
    await page.goto('/scenarios')
    await expect(page.locator('.el-table, .empty-state').first()).toBeVisible()
    await expect(page.getByRole('button', { name: /添加场景|新增|添加/ }).first()).toBeVisible()

    // 3. 访问 /base-models，验证新增基础模型表单包含元数据字段。
    await page.goto('/base-models')
    await expect(page.locator('.el-table, .empty-state').first()).toBeVisible()
    await page.getByRole('button', { name: /添加基础模型|新增|添加/ }).first().click()
    await expect(page.getByRole('dialog', { name: /基础模型/ })).toBeVisible()
    await expect(page.locator('label').filter({ hasText: /名称|来源路径|显存|量化类型|硬件类型/ }).first()).toBeVisible()
  })
})
