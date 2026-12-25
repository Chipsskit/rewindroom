import { expect, test } from '@playwright/test'
import { Person } from '../e2e/people.ts'
import { save } from './save.ts'

/** From the click on "Save correction" in one browser to the changed timeline in another one. */
test('live delay', async ({ browser, baseURL }) => {
  const asha = await Person.open(browser, baseURL)
  const meera = await Person.open(browser, baseURL)
  await meera.join(await asha.startRun(), 'Meera')
  await asha.button('Pause').click()
  await expect(meera.status).toContainText('Paused')
  await asha.find('LN-0002')
  await asha.button('LN-0002').click()
  await asha.page.evaluate(() => {
    const clicked = (event: Event) => {
      if ((event.target as Element).textContent === 'Save correction')
        document.body.dataset['clicked'] = String(Date.now())
    }
    document.addEventListener('click', clicked, true)
  })
  await meera.page.evaluate(() => {
    const list = document.querySelector('[aria-label="Timeline"]')
    if (!list) throw new Error('There is no timeline')
    const changed = () =>
      requestAnimationFrame(() => (document.body.dataset['seen'] = String(Date.now())))
    new MutationObserver(changed).observe(list, { childList: true })
  })

  const times: number[] = []
  const read = (person: Person, name: string) =>
    person.page.evaluate((key) => Number(document.body.dataset[key]), name)
  for (let i = 1; i <= 40; i++) {
    const before = await meera.stepNumbers()
    const amount = asha.page.getByRole('textbox', { name: 'Outstanding' })
    await amount.fill(String(1_000 + i))
    await asha.button('Save correction').click()
    await expect(meera.timeline.getByRole('button')).toHaveCount(before.length + 1)
    await meera.page.evaluate(() => new Promise(requestAnimationFrame))
    times.push((await read(meera, 'seen')) - (await read(asha, 'clicked')))
    await expect(asha.button('Save correction')).toBeDisabled()
  }
  save('live-delay', times, {
    what: 'From the click on "Save correction" to the new entry in another browser window',
    conditions: 'Browsers, API and Postgres on one computer, so without the internet in between',
  })
})
