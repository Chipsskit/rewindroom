import { readFileSync } from 'node:fs'
import { createServer } from 'node:http'
import type { AddressInfo } from 'node:net'
import { extname } from 'node:path'
import { brotliCompressSync } from 'node:zlib'
import { test } from '@playwright/test'
import { save } from './save.ts'

const TYPES: Record<string, string> = {
  '.html': 'text/html',
  '.js': 'text/javascript',
  '.css': 'text/css',
  '.json': 'application/json',
  '.woff2': 'font/woff2',
}

/**
 * From opening the address to a visible ledger with the recording playing. The API does not exist here, as
 * when Render sleeps. Every visit has an empty cache, a slow phone's processor and a slow 4G line.
 */
test('first screen', async ({ browser, baseURL }, { project }) => {
  const isLive = project.name === 'measure' // see playwright.live.config.ts
  // Compressed like on Vercel. `vite preview` sends everything uncompressed.
  const files = new Map<string, { type: string; body: Buffer }>()
  const server = createServer((request, response) => {
    const path = request.url === '/' ? '/index.html' : (request.url ?? '')
    let file = files.get(path)
    if (!file) {
      const type = TYPES[extname(path)]
      if (!type) return void response.writeHead(404).end()
      const raw = readFileSync(new URL(`../dist${path}`, import.meta.url))
      file = { type, body: type === 'font/woff2' ? raw : brotliCompressSync(raw) }
      files.set(path, file)
    }
    response.writeHead(200, {
      'Content-Type': file.type,
      ...(file.type === 'font/woff2' ? {} : { 'Content-Encoding': 'br' }),
    })
    response.end(file.body)
  })
  await new Promise<void>((ready) => server.listen(0, '127.0.0.1', ready))
  const local = `http://127.0.0.1:${(server.address() as AddressInfo).port}/`
  const address = isLive && baseURL ? baseURL : local

  const visit = async () => {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 } })
    const page = await context.newPage()
    const devtools = await context.newCDPSession(page)
    await devtools.send('Emulation.setCPUThrottlingRate', { rate: 4 })
    await devtools.send('Network.enable')
    await devtools.send('Network.emulateNetworkConditions', {
      offline: false,
      latency: 150,
      downloadThroughput: (1.6 * 1024 * 1024) / 8,
      uploadThroughput: (750 * 1024) / 8,
    })
    await page.addInitScript(() => {
      const look = () => {
        if (document.querySelector('tbody th button')) {
          requestAnimationFrame(() => performance.mark('ledger-visible'))
        } else requestAnimationFrame(look)
      }
      look()
    })
    await page.goto(address, { waitUntil: 'commit' })
    const time = await page.waitForFunction(
      () => performance.getEntriesByName('ledger-visible')[0]?.startTime,
    )
    const result = (await time.jsonValue()) as number
    await context.close()
    return result
  }
  await visit() // compresses the files
  const times: number[] = []
  for (let i = 0; i < 10; i++) times.push(await visit())
  server.close()
  const bytes = [...files.values()].reduce((sum, { body }) => sum + body.length, 0)
  if (isLive) {
    save('first-screen-live', times, {
      what: `From opening ${address} to a visible ledger`,
      conditions: 'Empty cache, 4 times slower processor, 1.6 Mbit/s with 150 ms delay, from India',
    })
    return
  }
  save('first-screen', times, {
    what: 'From opening the address to a visible ledger, with no API running',
    conditions: 'Empty cache, 4 times slower processor, 1.6 Mbit/s with 150 ms delay, local server',
    kilobytes_loaded: Math.round(bytes / 1024),
  })
})
