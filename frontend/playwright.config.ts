import { defineConfig } from '@playwright/test'
export default defineConfig({
  testDir: './e2e', timeout: 60_000, workers: 1, reporter: 'list',
  use: { baseURL: 'http://localhost:5173', viewport: { width: 1440, height: 900 } },
})
