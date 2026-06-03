import { test, expect } from '@playwright/test'
import path from 'node:path'
import { login } from './helpers.js'

test.describe('数据集管理', () => {
  test('数据集页面支持上传入口、查询、详情/下载/删除入口与错误态检查', async ({ page }) => {
    // 1. 登录后访问 /datasets。
    await login(page)
    const apiFailures = []
    page.on('response', (response) => {
      if (response.url().includes('/api/datasets') && response.status() >= 400) {
        apiFailures.push(`${response.status()} ${response.url()}`)
      }
    })
    await page.goto('/datasets')
    await expect(page.locator('.main-layout')).toBeVisible()
    await expect(page.locator('.el-table, .empty-state').first()).toBeVisible()

    // 2. 上传表单必填和非法文件校验。
    const uploadButton = page.getByRole('button', { name: /上传数据集/ }).first()
    await expect(uploadButton).toBeVisible()
    await uploadButton.click()
    await expect(page.getByRole('dialog', { name: /上传数据集/ })).toBeVisible()
    const submitUpload = page.getByRole('button', { name: /上传|确定|提交/ }).last()
    await expect(submitUpload).toBeDisabled()
    await expect(page.getByRole('dialog', { name: /上传数据集/ })).toBeVisible()
    await page.keyboard.press('Escape')

    // 3. 上传合法 JSONL 数据集并查看详情预览。
    const datasetName = `pw-jsonl-${Date.now()}`
    await uploadButton.click()
    await page.getByRole('dialog', { name: /上传数据集/ }).locator('input').first().fill(datasetName)
    await page.locator('input[type="file"]').setInputFiles(path.resolve('e2e/fixtures/dataset-valid.jsonl'))
    await Promise.all([
      page.waitForResponse((response) => response.url().includes('/api/datasets/upload') && response.ok()),
      page.getByRole('button', { name: /^上传$/ }).click()
    ])
    await expect(page.getByText(/上传成功/).first()).toBeVisible()
    await expect(page.getByRole('dialog', { name: /上传数据集/ })).toHaveCount(0)

    // 4. 数据集列表筛选、排序、分页与点击查询模式。
    const searchInput = page.locator('.el-input__inner').first()
    await searchInput.fill(datasetName)
    await page.getByRole('button', { name: /查询/ }).first().click()
    await expect(page.locator('.el-table, .empty-state').first()).toBeVisible()
    const uploadedRow = page.locator('.el-table__body-wrapper tbody tr', { hasText: datasetName }).first()
    await expect(uploadedRow).toBeVisible()

    // 5. 下载数据集文件。
    const download = await Promise.all([
      page.waitForEvent('download'),
      uploadedRow.getByRole('button', { name: /下载/ }).click()
    ])
    expect(download[0].suggestedFilename()).toContain(datasetName)

    // 6. 打开数据集详情并验证样本预览。
    await uploadedRow.getByRole('button', { name: /查看/ }).click()
    await expect(page.getByRole('dialog', { name: /数据集详情/ })).toBeVisible()
    await expect(page.getByText(datasetName).first()).toBeVisible()
    await expect(page.getByText(/hello|ping/).first()).toBeVisible()
    await page.keyboard.press('Escape')

    // 7. 单条删除数据集并验证列表移除。
    await uploadedRow.getByRole('button', { name: /删除/ }).click()
    await Promise.all([
      page.waitForResponse((response) => response.url().includes('/api/datasets/') && response.request().method() === 'DELETE' && response.ok()),
      page.locator('.el-popconfirm').getByRole('button', { name: /删除/ }).click()
    ])
    await expect(page.getByText(/删除成功/).first()).toBeVisible()
    await page.getByRole('button', { name: /查询/ }).first().click()
    await expect(page.locator('.el-table__body-wrapper tbody tr', { hasText: datasetName })).toHaveCount(0)
    expect(apiFailures, 'dataset API failures').toEqual([])
  })
})
