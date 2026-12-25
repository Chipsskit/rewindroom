import { AxeBuilder } from '@axe-core/playwright'
import { chromium, expect, firefox, test } from '@playwright/test'
import { Person } from './people.ts'

test('an Operator in Chromium and a Viewer in Firefox share one run', async ({ baseURL }) => {
  test.setTimeout(150_000) // upper limits, long enough for a database on another continent
  const browsers = await Promise.all([chromium.launch(), firefox.launch()])
  try {
    const asha = await Person.open(browsers[0], baseURL)
    const meera = await Person.open(browsers[1], baseURL)
    const both = [asha, meera]

    await test.step('both are in the room, and only the Operator has controls', async () => {
      await meera.join(await asha.startRun(), 'Meera')
      for (const person of both) await expect(person.room).toContainText(/Asha.*Meera/s)
      await expect(asha.button('Pause')).toBeVisible()
      await expect(meera.button('Pause')).toHaveCount(0)
      for (const person of both) await expect(person.timeline).toContainText('Currency: USD → INR')
    })

    await test.step('a pause stops the agent for everybody', async () => {
      await asha.button('Pause').click()
      for (const person of both) await expect(person.status).toContainText('Paused')
      const steps = await meera.stepNumbers()
      await meera.page.waitForTimeout(1_500) // longer than two steps of the agent
      expect(await meera.stepNumbers()).toEqual(steps)
    })

    await test.step('a correction reaches the Viewer', async () => {
      await asha.setOutstanding('LN-0002', '1234.50')
      await meera.find('LN-0002')
      await expect(meera.row('LN-0002')).toContainText('1,234.50')
      await meera.button('LN-0002').click()
      await expect(meera.page.getByText('Only an Operator can correct a loan.')).toBeVisible()
    })

    await test.step('the agent carries on to the end', async () => {
      await asha.button('Resume').click()
      for (const person of both)
        await expect(person.status).toContainText('Finished', { timeout: 90_000 })
      expect(await meera.changedLoans()).toBe(await asha.changedLoans())
    })

    await test.step('a rewind asks about the correction, and keeps it', async () => {
      await asha.timeline.getByRole('button', { name: /Started the run/ }).click()
      await asha.button('Rewind to here').click()
      const dialog = asha.page.getByRole('dialog')
      await expect(dialog).toContainText('LN-0002, edited by Asha')
      await expect(dialog.getByRole('button', { name: 'Rewind to step 1' })).toBeDisabled()
      await dialog.getByLabel(/Keep Asha/).check()
      await dialog.getByRole('button', { name: 'Rewind to step 1' }).click()

      for (const person of both) {
        await expect(person.timeline).toContainText('Rewound to step 1')
        await expect(person.status).toContainText('Paused')
      }
      const ledger = await asha.changedLoans()
      expect(await meera.changedLoans()).toBe(ledger)
      expect(ledger).toContain('1,234.50')
      expect(ledger).toContain('USD') // the agent's repairs are gone again
      await expect(asha.row('LN-0002')).toContainText('edited by a person')
    })

    for (const person of both) expect(person.errors).toEqual([])
  } finally {
    await Promise.all(browsers.map((browser) => browser.close()))
  }
})

test('after a lost connection nothing is missing and nothing is there twice', async ({
  browser,
  baseURL,
}) => {
  const asha = await Person.open(browser, baseURL)
  const tomas = await Person.open(browser, baseURL)
  let isOffline = false
  let cut = () => {}
  await tomas.page.routeWebSocket(/\/ws$/, (socket) => {
    if (isOffline) void socket.close({ code: 1012 })
    else {
      const server = socket.connectToServer()
      cut = () => {
        void socket.close({ code: 1012 })
        void server.close()
      }
    }
  })
  await tomas.join(await asha.startRun(), 'Tomas')
  await expect(tomas.room).toContainText('Tomas')

  isOffline = true
  cut()
  await expect(tomas.page.getByText('Connection lost. Reconnecting')).toBeVisible()
  await expect(asha.room).not.toContainText('Tomas')
  await asha.setOutstanding('LN-0002', '10')
  await asha.button('Pause').click()
  await expect(asha.status).toContainText('Paused')
  await expect(tomas.timeline).not.toContainText('Corrected LN-0002')

  isOffline = false
  await expect(tomas.status).toContainText('Paused', { timeout: 20_000 })
  const steps = await tomas.stepNumbers()
  expect(steps).toEqual(steps.map((_, index) => index + 1))
  expect(steps).toEqual(await asha.stepNumbers())
  expect(await tomas.changedLoans()).toBe(await asha.changedLoans())
})

test('no known accessibility problems on the pages and in the dialogs', async ({
  browser,
  baseURL,
}) => {
  const asha = await Person.open(browser, baseURL)
  const check = async () => {
    const { violations } = await new AxeBuilder({ page: asha.page }).analyze()
    expect(violations.map(({ id, nodes }) => [id, nodes.map((node) => node.html)])).toEqual([])
  }
  await asha.page.goto('/')
  await expect(asha.timeline).toContainText('Started the run')
  await check()
  await asha.button('Run live').click()
  await expect(asha.page.getByText('Choose who you are')).toBeVisible()
  await check()
  await asha.startRun()
  await asha.setOutstanding('LN-0002', '10')
  await asha.button('Pause').click()
  await expect(asha.status).toContainText('Paused')
  await asha.button('LN-0002').click()
  await check()
  await asha.timeline.getByRole('button', { name: /Started the run/ }).click()
  await asha.button('Rewind to here').click()
  await expect(asha.page.getByRole('dialog')).toBeVisible()
  await check()
})
