import { expect } from '@playwright/test'

export async function login(page) {
  await page.goto('/login')
  await page.locator('input[autocomplete="username"]').fill('admin')
  await page.locator('input[autocomplete="current-password"]').fill('admin123')

  await Promise.all([
    page.waitForURL('**/dashboard', { timeout: 15_000 }),
    page.locator('.login-btn').click()
  ])

  await expect(page.locator('.main-layout')).toBeVisible()
  await expect(page.locator('.username')).toContainText('admin')
}

export async function expectHealthyPage(page, path) {
  const failedResponses = []
  page.on('response', (response) => {
    const url = response.url()
    if (url.includes('/api/') && response.status() >= 400) {
      failedResponses.push(`${response.status()} ${url}`)
    }
  })

  await page.goto(path)
  await expect(page.locator('.main-layout')).toBeVisible()
  await expect(page.locator('.main')).toBeVisible()
  await expect(page.locator('.el-table, .el-card, .dashboard, .profile-page').first()).toBeVisible()
  await page.waitForLoadState('networkidle')

  expect(failedResponses, `API failures while loading ${path}`).toEqual([])
}
