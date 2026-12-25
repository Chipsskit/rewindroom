import { defineConfig } from '@playwright/test'

const isCI = Boolean(process.env.CI)
// Not the ports of `make api` and `make web`: a test must never meet a server with a real model and its quota.
const API_PORT = 8101
const PAGE = 'http://localhost:4174'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: true, // each test has its own run, and the server allows three at a time
  workers: isCI ? 2 : 3,
  forbidOnly: isCI,
  retries: isCI ? 1 : 0,
  reporter: isCI ? [['github'], ['html', { open: 'never' }]] : [['list']],
  use: { baseURL: PAGE, trace: 'retain-on-failure' },
  // The real API with a scripted stand-in for the AI, and the built page with production's security headers.
  webServer: [
    {
      command: `uv run uvicorn --factory evals.demo_app:create_demo_app --port ${API_PORT}`,
      cwd: '../api',
      env: { REWINDROOM_DEMO_DELAY: '0.6', REWINDROOM_RUNS_PER_DAY: '100000' },
      url: `http://127.0.0.1:${API_PORT}/healthz`,
      // Never a server that was already there: it may run older code or a real model.
      reuseExistingServer: false,
    },
    {
      command: 'npm run build && npm run preview -- --port 4174 --strictPort',
      env: { API_PORT: String(API_PORT) },
      url: PAGE,
      reuseExistingServer: false,
    },
  ],
})
