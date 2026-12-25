import { defineConfig } from '@playwright/test'
import tests from './playwright.config.ts'

/** `make measure-web`: the same servers as the browser tests, one measurement at a time. */
export default defineConfig({
  ...tests,
  testDir: './measure',
  testMatch: '*.measure.ts',
  workers: 1,
  retries: 0,
})
