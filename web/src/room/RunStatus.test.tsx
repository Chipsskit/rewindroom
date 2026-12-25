import { act, render, screen } from '@testing-library/react'
import { RunStatus } from './RunStatus.tsx'
import type { RoomState } from './state.ts'

const running: RoomState = {
  id: 'r',
  model: 'some-model',
  status: 'running',
  pauseRequested: false,
  head: 4,
  rows: new Map(),
  events: [],
}
const wait = (ms: number) => act(() => vi.advanceTimersByTime(ms))
const status = () => screen.getByRole('status', { name: 'Run' })

beforeEach(() => vi.useFakeTimers())
afterEach(() => vi.useRealTimers())

test('a slow step says that it waits for the AI model, until the next step arrives', () => {
  const { rerender } = render(<RunStatus state={running} isConnected />)
  wait(5000)
  expect(status()).toHaveTextContent('The agent is at work')
  wait(1000)
  expect(status()).toHaveTextContent('Waiting for the AI model')

  rerender(<RunStatus state={{ ...running, head: 5 }} isConnected />)
  expect(status()).toHaveTextContent('The agent is at work')
})

test('steps at a normal pace never show the message', () => {
  const { rerender } = render(<RunStatus state={running} isConnected />)
  for (let head = 5; head < 10; head++) {
    wait(4000)
    expect(status()).toHaveTextContent('The agent is at work')
    rerender(<RunStatus state={{ ...running, head }} isConnected />)
  }
})

test.each([
  ['the connection is lost', { state: running, isConnected: false }],
  ['the run is paused', { state: { ...running, status: 'paused' as const }, isConnected: true }],
  ['a recording plays', { state: running, isRecorded: true }],
])('the model is not blamed while %s', (_, props) => {
  render(<RunStatus {...props} />)
  wait(60_000)
  expect(status()).not.toHaveTextContent('Waiting for the AI model')
})
