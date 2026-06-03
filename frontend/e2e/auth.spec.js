import { test, expect } from '@playwright/test'
import { login } from './helpers.js'

test('admin can sign in and sign out', async ({ page }) => {
  await login(page)

  await page.locator('.user-trigger').click()
  await page.locator('.el-dropdown-menu__item').filter({ hasText: /./ }).last().click()

  await expect(page).toHaveURL(/\/login$/)
  await expect(page.locator('.login-box')).toBeVisible()
})

test('protected pages redirect anonymous users to login', async ({ page }) => {
  await page.goto('/datasets')

  await expect(page).toHaveURL(/\/login\?redirect=\/datasets$/)
  await expect(page.locator('.login-box')).toBeVisible()
})
