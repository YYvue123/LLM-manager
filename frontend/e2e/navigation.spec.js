import { test } from '@playwright/test'
import { expectHealthyPage, login } from './helpers.js'

const pages = [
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

test.beforeEach(async ({ page }) => {
  await login(page)
})

for (const path of pages) {
  test(`${path} loads without API errors`, async ({ page }) => {
    await expectHealthyPage(page, path)
  })
}
