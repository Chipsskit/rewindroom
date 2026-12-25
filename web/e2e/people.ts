import { expect, type Browser, type Page } from '@playwright/test'

/** One person at one browser, and what they can see and do in a room. */
export class Person {
  readonly page: Page
  readonly errors: string[] = []

  private constructor(page: Page) {
    this.page = page
    page.on('pageerror', (error) => this.errors.push(error.message))
    page.on('console', (message) => {
      // Chromium logs every refused request. A 409 is how the server asks what to keep. Over HTTP/2 the
      // message has no "(Conflict)".
      if (message.type() === 'error' && !message.text().includes('status of 409'))
        this.errors.push(message.text())
    })
  }

  static async open(browser: Browser, baseURL: string | undefined) {
    const context = await browser.newContext({ baseURL, viewport: { width: 1360, height: 820 } })
    return new Person(await context.newPage())
  }

  async signIn(name: string) {
    await this.page.getByRole('button', { name: new RegExp(`^${name},`) }).click()
  }

  async startRun() {
    await this.page.goto('/')
    await this.button('Run live').click()
    await this.signIn('Asha')
    await this.page.getByRole('button', { name: 'Start run' }).click()
    await this.page.waitForURL(/run=/) // the recording has a timeline too
    await expect(this.timeline).toContainText('Started the run')
    return this.page.url()
  }

  async join(url: string, name: string) {
    await this.page.goto(url)
    await this.signIn(name)
    await expect(this.timeline).toContainText('Started the run')
  }

  button = (name: string) => this.page.getByRole('button', { name, exact: true })

  get status() {
    return this.page.getByRole('status', { name: 'Run' })
  }
  get timeline() {
    return this.page.getByRole('list', { name: 'Timeline' })
  }
  get room() {
    return this.page.getByRole('list', { name: 'In this room' })
  }
  row = (loanId: string) =>
    this.page.getByRole('row').filter({ has: this.page.getByRole('button', { name: loanId }) })

  async find(loanId: string) {
    await this.page.getByRole('searchbox').fill(loanId)
  }

  async setOutstanding(loanId: string, amount: string) {
    await this.find(loanId)
    await this.button(loanId).click()
    await this.page.getByRole('textbox', { name: 'Outstanding' }).fill(amount)
    await this.button('Save correction').click()
    await expect(this.timeline).toContainText(`Corrected ${loanId}`)
    await this.button('Close').click()
  }

  /** Step numbers as the timeline shows them, oldest first. */
  async stepNumbers() {
    const texts = await this.timeline.getByRole('button').allInnerTexts()
    return texts.map((text) => Number.parseInt(text, 10)).toReversed()
  }

  /** Every loan that ever changed, as this person sees it now. */
  async changedLoans() {
    await this.page.getByRole('searchbox').fill('')
    await this.page.getByLabel('Only changed').check()
    return this.page.getByRole('region', { name: 'Ledger' }).locator('tbody').innerText()
  }
}
