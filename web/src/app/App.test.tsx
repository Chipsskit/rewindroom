import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { signInAs, signOut } from '@/session/session.ts'
import { App } from './App.tsx'

const asha = { id: 'a', name: 'Asha', role: 'operator' as const }
const session = { token: 'secret', expires_at: '2999-01-01T00:00:00Z', user: asha }

type Answer = (request: Request) => Response
function answerWith(answer: Answer) {
  const requests: Request[] = []
  vi.stubGlobal('fetch', async (request: Request) => {
    requests.push(request)
    return answer(request)
  })
  return requests
}

function renderApp() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <App />
    </QueryClientProvider>,
  )
  return userEvent.setup()
}

afterEach(() => {
  signOut()
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

test('one click signs in, and later requests carry the token', async () => {
  const requests = answerWith((request) =>
    request.url.endsWith('/sessions')
      ? Response.json(session)
      : Response.json({ code: 'QUOTA_EXHAUSTED', message: 'Used up for today.' }, { status: 429 }),
  )
  const user = renderApp()
  await user.click(screen.getByRole('button', { name: /Asha/ }))
  await user.click(await screen.findByRole('button', { name: 'Start run' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Used up for today.')
  expect(requests.at(-1)?.headers.get('Authorization')).toBe('Bearer secret')
})

test('a Viewer cannot start a run and can join a room', async () => {
  signInAs({ ...session, user: { ...asha, name: 'Meera', role: 'viewer' } })
  const user = renderApp()
  expect(screen.queryByRole('button', { name: 'Start run' })).not.toBeInTheDocument()
  await user.type(screen.getByLabelText(/Paste the link/), 'https://example.com/')
  await user.click(screen.getByRole('button', { name: 'Join room' }))
  expect(screen.getByRole('alert')).toHaveTextContent('There is no room in this link')
})

test('an expired sign-in leads back to the accounts', async () => {
  signInAs(session)
  answerWith(() => Response.json({ code: 'NOT_SIGNED_IN', message: 'Expired' }, { status: 401 }))
  const user = renderApp()
  await user.click(screen.getByRole('button', { name: 'Start run' }))
  expect(await screen.findByText('Choose who you are')).toBeInTheDocument()
})

test('says so when the server cannot be reached', async () => {
  answerWith(() => {
    throw new TypeError('Failed to fetch')
  })
  const user = renderApp()
  await user.click(screen.getByRole('button', { name: /Asha/ }))
  expect(await screen.findByRole('alert')).toHaveTextContent('The server cannot be reached')
})
