import { expect, test } from '@playwright/test'
import { Person } from './people.ts'

test('the first screen plays while the server is down, and the quota message leads back to it', async ({
  browser,
  baseURL,
}) => {
  const visitor = await Person.open(browser, baseURL)
  const { page } = visitor
  let isAsleep = true
  let asked = 0
  await page.route(/\/(healthz|v1\/.*)$/, async (route) => {
    asked++
    if (isAsleep) await route.abort()
    else await route.fallback()
  })
  await page.goto('/')
  await expect(page.getByText(/^Recorded run, captured on/)).toBeVisible()
  await expect(visitor.timeline).toContainText('Currency: USD → INR')
  expect(asked).toBe(0)

  await visitor.button('Run live').click()
  await visitor.signIn('Asha')
  await expect(page.getByText(/Waking the free server/)).toBeVisible()
  await expect(visitor.timeline).toContainText('Corrected LN-1417') // the recording goes on
  isAsleep = false

  // The server's own typed refusal, as the API tests prove it. Here it only has to reach the screen.
  await page.route('**/v1/runs', (route) =>
    route.fulfill({
      status: 429,
      json: { code: 'QUOTA_EXHAUSTED', message: 'All live runs for today are used.' },
    }),
  )
  await visitor.button('Start run').click()
  await expect(page.getByRole('alert')).toContainText('You are watching the recorded run instead')
  await expect(page.getByText(/^Recorded run, captured on/)).toBeVisible()
})
