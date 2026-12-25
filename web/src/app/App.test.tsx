import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import run from '@/recording/run.json?raw'
import { signInAs, signOut } from '@/session/session.ts'
import { App } from './App.tsx'

const asha = { id: 'a', name: 'Asha', role: 'operator' as const }
const session = { token: 'secret', expires_at: '2999-01-01T00:00:00Z', user: asha }
const RUN_ID = '11111111-2222-3333-4444-555555555555'

/** The recording is a static file, so it is there whatever the server does. */
function answerWith(answer: (request: Request) => Response) {
  const requests: Request[] = []
  vi.stubGlobal('fetch', async (request: Request | string) => {
    if (typeof request === 'string') return new Response(run)
    requests.push(request)
    return request.url.endsWith('/healthz') && !isAsleep
      ? Response.json({ status: 'ok' })
      : answer(request)
  })
  return requests
}
let isAsleep = false

function renderApp(address = '/') {
  window.history.replaceState(null, '', address)
  render(
    <QueryClientProvider client={new QueryClient()}>
      <App />
    </QueryClientProvider>,
  )
  return userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
}

const click = async (user: ReturnType<typeof renderApp>, name: string | RegExp) =>
  user.click(await screen.findByRole('button', { name }))

beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }))
afterEach(() => {
  signOut()
  isAsleep = false
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

test('the first screen plays the recording, says so, and asks the server for nothing', async () => {
  const requests = answerWith(() => new Response(null, { status: 500 }))
  const user = renderApp()
  expect(await screen.findByText(/Recorded run, captured on 25 December 2026/)).toBeInTheDocument()
  const timeline = screen.getByRole('list', { name: 'Timeline' })
  expect(timeline).not.toHaveTextContent('Check currencies')
  await act(() => vi.advanceTimersByTimeAsync(2_000))
  expect(timeline).toHaveTextContent('Check currencies')

  await click(user, 'Stop playback')
  const before = timeline.textContent
  await act(() => vi.advanceTimersByTimeAsync(10_000))
  expect(timeline.textContent).toBe(before)

  await click(user, 'Go on playing')
  // Each event sets the timer for the next one, so time has to pass in small steps.
  for (let i = 0; i < 40; i++) await act(() => vi.advanceTimersByTimeAsync(2_000))
  expect(screen.getByRole('status', { name: 'Run' })).toHaveTextContent('Finished')
  expect(screen.queryByRole('button', { name: 'Pause' })).not.toBeInTheDocument()

  await click(user, 'Play again')
  expect(screen.getByRole('list', { name: 'Timeline' })).not.toHaveTextContent('Check currencies')
  expect(requests).toEqual([])
})

test('"Run live" wakes the server, and a click on an account waits until it is awake', async () => {
  isAsleep = true
  const requests = answerWith((request) =>
    request.url.endsWith('/sessions')
      ? Response.json(session)
      : new Response(null, { status: 502 }),
  )
  const user = renderApp()
  await click(user, 'Run live')
  await click(user, /^Asha,/)
  await act(() => vi.advanceTimersByTimeAsync(10_000))
  expect(screen.getByText(/Waking the free server/)).toBeInTheDocument()
  expect(requests.length).toBeGreaterThan(2)
  expect(requests.every(({ url }) => url.endsWith('/healthz'))).toBe(true)

  isAsleep = false
  await act(() => vi.advanceTimersByTimeAsync(4_000))
  expect(await screen.findByRole('button', { name: 'Start run' })).toBeInTheDocument()
})

test('starting a run also waits, because the server may have fallen asleep since the sign-in', async () => {
  signInAs(session)
  isAsleep = true
  const requests = answerWith(() => new Response(null, { status: 502 }))
  const user = renderApp()
  await click(user, 'Run live')
  await click(user, 'Start run')
  await act(() => vi.advanceTimersByTimeAsync(7_000))
  expect(requests.length).toBeGreaterThan(1)
  expect(requests.every(({ url }) => url.endsWith('/healthz'))).toBe(true)
})

test('without quota the page says so and goes back to the recording, with the same label', async () => {
  signInAs(session)
  const requests = answerWith(() =>
    Response.json({ code: 'QUOTA_EXHAUSTED', message: 'Used up for today.' }, { status: 429 }),
  )
  const user = renderApp()
  await click(user, 'Run live')
  await click(user, 'Start run')
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Used up for today. You are watching the recorded run instead.',
  )
  expect(screen.queryByRole('button', { name: 'Start run' })).not.toBeInTheDocument()
  expect(screen.getByText(/Recorded run, captured on/)).toBeInTheDocument()
  expect(requests.at(-1)?.headers.get('Authorization')).toBe('Bearer secret')
})

test('a Viewer cannot start a run and can join a room', async () => {
  signInAs({ ...session, user: { ...asha, name: 'Meera', role: 'viewer' } })
  answerWith(() => new Response(null, { status: 500 }))
  const user = renderApp()
  await click(user, 'Run live')
  expect(screen.queryByRole('button', { name: 'Start run' })).not.toBeInTheDocument()
  await user.type(screen.getByLabelText(/Paste the link/), 'https://example.com/')
  await click(user, 'Join room')
  expect(screen.getByRole('alert')).toHaveTextContent('There is no room in this link')
})

test('an expired sign-in leads back to the accounts', async () => {
  signInAs(session)
  answerWith(() => Response.json({ code: 'NOT_SIGNED_IN', message: 'Expired' }, { status: 401 }))
  const user = renderApp()
  await click(user, 'Run live')
  await click(user, 'Start run')
  expect(await screen.findByText('Choose who you are')).toBeInTheDocument()
})

test('a room link asks who you are, and says when the server cannot be reached', async () => {
  answerWith(() => {
    throw new TypeError('Failed to fetch')
  })
  const user = renderApp(`/?run=${RUN_ID}`)
  expect(screen.getByRole('heading', { name: 'Join a live room' })).toBeInTheDocument()
  await click(user, /^Asha,/)
  expect(await screen.findByRole('alert')).toHaveTextContent('The server cannot be reached')
  await click(user, 'Watch the recorded run instead')
  expect(await screen.findByText(/Recorded run, captured on/)).toBeInTheDocument()
})
