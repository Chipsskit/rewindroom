import type { RoomEvent } from '@/api/types.ts'
import { connectRoom, type Link } from './connection.ts'

class FakeSocket {
  static readonly OPEN = 1
  static all: FakeSocket[] = []
  static get newest() {
    const socket = FakeSocket.all.at(-1)
    if (!socket) throw new Error('No socket was opened')
    return socket
  }
  readyState = 0
  sent: string[] = []
  isClosed = false
  onopen?: () => void
  onmessage?: (message: { data: string }) => void
  onclose?: (event: { code: number }) => void
  constructor() {
    FakeSocket.all.push(this)
  }
  send(text: string) {
    this.sent.push(text)
  }
  close() {
    this.isClosed = true
  }
  accept() {
    this.readyState = 1
    this.onopen?.()
  }
  event(seq: number) {
    this.onmessage?.({ data: JSON.stringify({ type: 'event', event: { seq } }) })
  }
  pong() {
    this.onmessage?.({ data: '{"type":"pong"}' })
  }
}

const seen: number[] = []
const links: Link[] = []
const refused: string[] = []
let disconnect: () => void

beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal('WebSocket', FakeSocket)
  FakeSocket.all = []
  for (const list of [seen, links, refused]) list.length = 0
  disconnect = connectRoom({
    url: 'ws://room',
    token: 'secret',
    getHead: () => seen.at(-1) ?? 0,
    onEvent: (event: RoomEvent) => seen.push(event.seq),
    onPresence: () => {},
    onLink: (link) => links.push(link),
    onRefused: (why) => refused.push(why),
  })
  FakeSocket.newest.accept()
})

afterEach(() => {
  disconnect()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const hello = () => JSON.parse(FakeSocket.newest.sent[0] ?? '{}') as { after_seq: number }

test('comes back with its newest number and ignores what it already has', () => {
  FakeSocket.newest.event(1)
  FakeSocket.newest.event(2)
  FakeSocket.newest.onclose?.({ code: 1006 })
  expect(links.at(-1)).toBe('reconnecting')
  vi.advanceTimersByTime(1_000)
  FakeSocket.newest.accept()
  expect(FakeSocket.all).toHaveLength(2)
  expect(hello().after_seq).toBe(2)
  FakeSocket.newest.event(2)
  FakeSocket.newest.event(3)
  expect(seen).toEqual([1, 2, 3])
  expect(links.at(-1)).toBe('live')
})

test('a gap makes it ask again from the last good event', () => {
  FakeSocket.newest.event(1)
  const first = FakeSocket.newest
  first.event(3)
  expect(seen).toEqual([1])
  expect(first.isClosed).toBe(true)
  vi.advanceTimersByTime(1_000)
  FakeSocket.newest.accept()
  expect(hello().after_seq).toBe(1)
})

test('messages of a socket that was given up are ignored', () => {
  const first = FakeSocket.newest
  first.event(1)
  first.event(3) // a gap
  first.event(2)
  expect(seen).toEqual([1])
})

test.each([
  [4401, 'not_signed_in'],
  [4404, 'no_such_run'],
])('does not try again after %i', (code, why) => {
  FakeSocket.newest.onclose?.({ code })
  vi.advanceTimersByTime(60_000)
  expect(FakeSocket.all).toHaveLength(1)
  expect(refused).toEqual([why])
})

test('a connection that stopped answering is replaced', () => {
  vi.advanceTimersByTime(30_000)
  FakeSocket.newest.pong()
  vi.advanceTimersByTime(30_000)
  expect(FakeSocket.all).toHaveLength(1)
  vi.advanceTimersByTime(11_000) // no pong this time
  expect(FakeSocket.all).toHaveLength(2)
})

test('waits longer after each failure', () => {
  vi.spyOn(Math, 'random').mockReturnValue(1)
  const waits = [500, 1_000, 2_000, 4_000]
  waits.forEach((wait, failures) => {
    FakeSocket.newest.onclose?.({ code: 1006 })
    vi.advanceTimersByTime(wait - 1)
    expect(FakeSocket.all).toHaveLength(failures + 1)
    vi.advanceTimersByTime(1)
    expect(FakeSocket.all).toHaveLength(failures + 2)
  })
  vi.restoreAllMocks()
})

test('a hidden tab stops its pings after five minutes', () => {
  vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
  document.dispatchEvent(new Event('visibilitychange'))
  for (let minute = 0; minute < 10; minute += 0.5) {
    vi.advanceTimersByTime(30_000)
    FakeSocket.newest.pong()
  }
  const pings = FakeSocket.newest.sent.filter((text) => text.includes('ping')).length
  expect(pings).toBeGreaterThanOrEqual(9)
  expect(pings).toBeLessThanOrEqual(11)
  vi.restoreAllMocks()
})
