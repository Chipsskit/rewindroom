import { chromium, expect, firefox, test } from '@playwright/test'

// The room tests will use this shape: two real browsers, one for each person.
test('the page and the API work in two browsers at once', async ({ baseURL }) => {
  const browsers = await Promise.all([chromium.launch(), firefox.launch()])
  try {
    await Promise.all(
      browsers.map(async (browser) => {
        const page = await browser.newPage({ baseURL })
        const errors: string[] = []
        page.on('pageerror', (error) => errors.push(error.message))
        page.on('console', (message) => {
          if (message.type() === 'error') errors.push(message.text())
        })
        await page.goto('/')
        await expect(page.getByRole('heading', { name: 'RewindRoom' })).toBeVisible()
        await expect(page.getByRole('status')).toHaveText('API: ready')
        expect(errors).toEqual([])
      }),
    )
  } finally {
    await Promise.all(browsers.map((browser) => browser.close()))
  }
})
