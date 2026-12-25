import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import history from '../../../contract/history.json'
import { RoomPage } from './RoomPage.tsx'

const session = {
  token: 'secret',
  expires_at: '2999-01-01T00:00:00Z',
  user: { id: 'a', name: 'Meera', role: 'viewer' as const },
}
const [started] = history.events

afterEach(() => vi.unstubAllGlobals())

test('a live run that ran out of quota says so and offers the recorded run', async () => {
  const paused = {
    ...started,
    seq: 2,
    type: 'paused',
    actor: null,
    reason: 'quota_exhausted',
    next_step: null,
  }
  vi.stubGlobal(
    'WebSocket',
    class extends EventTarget {
      close() {}
    },
  )
  vi.stubGlobal('fetch', async ({ url }: Request) =>
    Response.json(
      url.endsWith('/events')
        ? [started, paused]
        : {
            id: 'r',
            model: 'some-model',
            status: 'paused',
            pause_requested: false,
            head_seq: 2,
            rows: history.start,
          },
    ),
  )
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RoomPage runId="r" session={session} />
    </QueryClientProvider>,
  )
  expect(await screen.findByRole('button', { name: 'Watch the recorded run' })).toBeInTheDocument()
  expect(screen.getByRole('status', { name: 'Run' })).toHaveTextContent(
    "The AI model's free requests for today are used up",
  )
  expect(screen.getByText('Live. Model: some-model')).toBeInTheDocument()
})
