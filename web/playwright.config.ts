import { defineConfig } from '@playwright/test'

const isCI = Boolean(process.env.CI)

export default defineConfig({
  testDir: './e2e',
  forbidOnly: isCI,
  retries: isCI ? 1 : 0,
  reporter: isCI ? [['github'], ['html', { open: 'never' }]] : [['list']],
  use: { baseURL: 'http://localhost:4173', trace: 'retain-on-failure' },
  // The real API and the built page with production's security headers.
  webServer: [
    {
      command: 'uv run uvicorn --factory rewindroom.app:create_app --port 8100',
      cwd: '../api',
      url: 'http://127.0.0.1:8100/healthz',
      reuseExistingServer: !isCI,
    },
    {
      command: 'npm run build && npm run preview -- --port 4173 --strictPort',
      url: 'http://localhost:4173',
      reuseExistingServer: !isCI,
    },
  ],
})
