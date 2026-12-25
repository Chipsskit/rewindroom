import type { RoomEvent, RoomMessage, User } from '@/api/types.ts'

export type Link = 'connecting' | 'live' | 'reconnecting' | 'closed'

interface Options {
  url: string
  token: string
  /** The newest event the page has. Asked at every connect, so nothing is missed or sent twice. */
  getHead: () => number
  onEvent: (event: RoomEvent) => void
  onPresence: (people: User[]) => void
  onLink: (link: Link) => void
  /** The server will not let us in, so trying again is useless. */
  onRefused: (why: 'not_signed_in' | 'no_such_run') => void
}

const NOT_SIGNED_IN = 4401
const NO_SUCH_RUN = 4404
const PING_EVERY = 30_000
const ANSWER_WITHIN = 10_000
/** After this long in a hidden tab, the page lets the free server fall asleep. */
const HIDDEN_FOR = 5 * 60_000
const LONGEST_WAIT = 15_000

/** Keeps the page connected to a room until the returned function is called. */
export function connectRoom(options: Options): () => void {
  let socket: WebSocket | undefined
  let attempt = 0
  let isDone = false
  let retry: ReturnType<typeof setTimeout> | undefined
  let silence: ReturnType<typeof setTimeout> | undefined
  let hiddenSince: number | null = document.hidden ? Date.now() : null

  function open() {
    clearTimeout(retry)
    retry = undefined
    options.onLink(attempt === 0 ? 'connecting' : 'reconnecting')
    const current = new WebSocket(options.url)
    socket = current
    current.onopen = () =>
      current.send(
        JSON.stringify({ type: 'hello', token: options.token, after_seq: options.getHead() }),
      )
    current.onmessage = (message: MessageEvent<string>) => {
      if (socket === current) receive(JSON.parse(message.data) as RoomMessage)
    }
    current.onclose = (event) => {
      if (socket === current) lost(event.code)
    }
  }

  function receive(message: RoomMessage) {
    clearTimeout(silence)
    attempt = 0
    options.onLink('live')
    if (message.type === 'presence') options.onPresence(message.people)
    if (message.type === 'event') {
      const next = options.getHead() + 1
      if (message.event.seq === next) options.onEvent(message.event)
      // Something is missing. Coming back asks for everything after the last good event.
      else if (message.event.seq > next) drop()
    }
  }

  function lost(code?: number) {
    clearTimeout(silence)
    socket = undefined
    if (isDone) return
    if (code === NOT_SIGNED_IN || code === NO_SUCH_RUN) {
      stop()
      options.onLink('closed')
      options.onRefused(code === NOT_SIGNED_IN ? 'not_signed_in' : 'no_such_run')
      return
    }
    options.onLink('reconnecting')
    // Longer each time and never the same, so a restarted server is not hit by everybody at once.
    const wait = Math.min(500 * 2 ** attempt, LONGEST_WAIT) * (0.5 + Math.random() / 2)
    attempt += 1
    retry = setTimeout(open, wait)
  }

  /** Does not wait for the browser's own close event, which can take minutes on a dead network. */
  function drop() {
    const old = socket
    socket = undefined
    old?.close()
    lost()
  }

  const ping = setInterval(() => {
    if (socket?.readyState !== WebSocket.OPEN) return
    if (hiddenSince !== null && Date.now() - hiddenSince > HIDDEN_FOR) return
    socket.send('{"type":"ping"}')
    clearTimeout(silence)
    silence = setTimeout(drop, ANSWER_WITHIN)
  }, PING_EVERY)

  const hurry = () => {
    if (retry !== undefined) open()
  }
  const onVisibility = () => {
    hiddenSince = document.hidden ? Date.now() : null
    if (!document.hidden) hurry()
  }

  function stop() {
    isDone = true
    clearTimeout(retry)
    clearTimeout(silence)
    clearInterval(ping)
    document.removeEventListener('visibilitychange', onVisibility)
    window.removeEventListener('online', hurry)
    const old = socket
    socket = undefined
    old?.close()
  }

  document.addEventListener('visibilitychange', onVisibility)
  window.addEventListener('online', hurry)
  open()
  return stop
}
