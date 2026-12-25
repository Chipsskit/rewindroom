import { defineConfig } from '@playwright/test'

/**
 * `make e2e-live`: the browser tests against the site that is online, with the real model.
 * It uses two of the day's live runs, so it is started by hand and never in CI.
 */
export default defineConfig({
  projects: [
    {
      name: 'tests',
      testDir: './e2e',
      grepInvert: /accessibility/, // the same page as in CI, and it would cost a third run
    },
    // `make measure-live` uses no live run.
    { name: 'measure', testDir: './measure', testMatch: 'first-screen.measure.ts' },
  ],
  workers: 2, // one file each, so the model works on one run at a time
  retries: 0,
  timeout: 90_000,
  reporter: [['list']],
  use: {
    baseURL: process.env.LIVE_URL ?? 'https://rewindroom.vercel.app',
    trace: 'retain-on-failure',
  },
})
