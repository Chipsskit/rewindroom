import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { App } from './App.tsx'

function renderApp() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  )
}

afterEach(() => vi.unstubAllGlobals())

test('says when the API is ready', async () => {
  vi.stubGlobal('fetch', async () => Response.json({ status: 'ok' }))
  renderApp()
  expect(await screen.findByText('API: ready')).toBeInTheDocument()
})

test('says when the API cannot be reached', async () => {
  vi.stubGlobal('fetch', async () => {
    throw new TypeError('Failed to fetch')
  })
  renderApp()
  expect(await screen.findByText('API: not reachable')).toBeInTheDocument()
})
