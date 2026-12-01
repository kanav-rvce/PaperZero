// Requires: seeded DB, API on :8000, Vite on :5173 (see README). Also writes docs/screenshots/*.png
import { test, expect, Page } from '@playwright/test'
import { DEMO_GROUPS } from '../src/content/demoAccounts'
const PW = (u: string) => DEMO_GROUPS.flatMap(g => g.accounts).find(a => a.username === u)!.password
const SHOT = '../docs/screenshots'

async function login(page: Page, u: string) {
  await page.goto('/login'); await page.getByLabel('Username').fill(u); await page.getByLabel('Password').fill(PW(u))
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL(url => !url.pathname.includes('login'))
}

test('login failure, protected routes and role navigation', async ({ page }) => {
  await page.goto('/dashboard'); await expect(page).toHaveURL(/login/)
  await page.screenshot({ path: `${SHOT}/01-login.png` })
  await page.getByLabel('Username').fill('admin'); await page.getByLabel('Password').fill('wrong'); await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toContainText(/invalid/i)
  await login(page, 'reviewer1'); await expect(page).toHaveURL(/reviews/)
  await page.goto('/security'); await expect(page).toHaveURL(/unauthorized/)
})

test('admin dashboard shows database-backed data + screenshots', async ({ page }) => {
  await login(page, 'admin'); await expect(page.getByRole('heading', { name: 'Operations dashboard' })).toBeVisible()
  await expect(page.getByTestId('stat-Total questions')).toContainText(/\d+/)
  await page.waitForTimeout(1200); await page.screenshot({ path: `${SHOT}/02-dashboard.png`, fullPage: true })
  await page.goto('/questions'); await page.waitForSelector('table'); await page.screenshot({ path: `${SHOT}/03-questions.png` })
  await page.goto('/security'); await page.waitForSelector('table'); await page.screenshot({ path: `${SHOT}/05-security.png` })
  await page.getByRole('tab', { name: 'Reviewer graph' }).click(); await page.waitForSelector('svg[aria-label="Reviewer relationship graph"]'); await page.screenshot({ path: `${SHOT}/06-reviewer-graph.png` })
  await page.goto('/audit'); await page.waitForSelector('table'); await page.getByRole('button', { name: 'Verify hash chain' }).click(); await expect(page.getByText(/Chain intact/)).toBeVisible(); await page.screenshot({ path: `${SHOT}/07-audit.png` })
  await page.goto('/examinations'); await page.waitForSelector('table'); await page.screenshot({ path: `${SHOT}/08-examinations.png` })
})

test('setter creates a question and sees it with a content hash', async ({ page }) => {
  await login(page, 'setter3'); await page.goto('/questions/new')
  await page.getByLabel('Question text').fill('How many moles are present in 88 g of CO2? (Molar mass 44 g/mol)')
  await page.locator('select').nth(0).selectOption({ label: 'Chemistry' }); await page.locator('select').nth(1).selectOption({ label: 'Stoichiometry' })
  for (const [l, t] of [['A', '1 mol'], ['B', '2 mol'], ['C', '4 mol'], ['D', '0.5 mol']]) await page.getByLabel(`Option ${l}`, { exact: true }).fill(t)
  await page.getByLabel('Correct answer B').check(); await page.getByRole('button', { name: 'Save as draft' }).click()
  await expect(page.getByText('Content hash (SHA-256)')).toBeVisible(); await page.screenshot({ path: `${SHOT}/04-question-detail.png` })
})

test('database intelligence page runs a curated SQL demo', async ({ page }) => {
  await login(page, 'auditor1'); await page.goto('/database'); await expect(page.getByText('Total records')).toBeVisible(); await page.waitForTimeout(800)
  await page.screenshot({ path: `${SHOT}/09-database-intelligence.png`, fullPage: true })
  await page.getByRole('tab', { name: 'SQL demonstration panel' }).click(); await page.getByRole('button', { name: /INNER JOIN/ }).click()
  await expect(page.getByText(/rows ·/)).toBeVisible(); await page.screenshot({ path: `${SHOT}/10-sql-demo.png` })
})
