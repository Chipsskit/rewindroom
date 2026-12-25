import history from '../../../contract/history.json'
import type { LedgerRow, RoomEvent } from '@/api/types.ts'
import { applyEvent, changedFields, findUndone, openRoom, rowsAt, type RoomState } from './state.ts'

/** Made by the real server. api/tests/test_shared_history.py replays the same file in Python. */
const start = history.start as LedgerRow[]
const events = history.events as RoomEvent[]

const empty: RoomState = {
  id: 'run',
  model: 'test',
  status: 'running',
  pauseRequested: false,
  head: 0,
  rows: new Map(start.map((row) => [row.loan.loan_id, row])),
  events: [],
}
const states = events.reduce<RoomState[]>(
  (all, event) => [...all, applyEvent(all.at(-1) ?? empty, event)],
  [],
)
const last = states.at(-1) ?? empty

function ledgerAfter(seq: number): Map<string, LedgerRow> {
  const saved = history.after.find((moment) => moment.seq === seq)
  if (!saved) throw new Error(`No saved ledger for event ${seq}`)
  const rows = new Map(start.map((row) => [row.loan.loan_id, row]))
  for (const row of saved.rows as LedgerRow[]) rows.set(row.loan.loan_id, row)
  return rows
}

test.each(history.after)('event $seq gives the same ledger as the server', (moment) => {
  const state = states[moment.seq - 1]
  expect(state?.head).toBe(moment.seq)
  expect([...(state?.rows ?? [])]).toEqual([...ledgerAfter(moment.seq)])
  expect(state?.pauseRequested).toBe(moment.pause_requested)
})

test('the status after a pause', () => expect(last.status).toBe('paused'))

test.each(history.after)('looking back from the end to event $seq', (moment) => {
  expect([...rowsAt(last, moment.seq)]).toEqual([...ledgerAfter(moment.seq)])
})

test('an event that comes twice or too early changes nothing', () => {
  const [first, second, third] = events
  if (!first || !second || !third) throw new Error('The history is too short')
  const state = applyEvent(applyEvent(empty, first), second)
  expect(applyEvent(state, second)).toBe(state)
  expect(applyEvent(applyEvent(empty, first), third).head).toBe(1)
})

test('a snapshot and a newer history end at the newest event', () => {
  const moment = states[4]
  if (!moment) throw new Error('The history is too short')
  const view = {
    id: 'run',
    model: 'test',
    status: moment.status,
    pause_requested: false,
    head_seq: 5,
    created_at: '',
    rows: [...moment.rows.values()],
  }
  const room = openRoom(view, events)
  expect(room.events).toEqual(events)
  expect([...room.rows]).toEqual([...last.rows])
})

test('undone events, with a kept correction and a rewind that was rewound', () => {
  // 7 rewinds to 2 and keeps the correction of event 6. 9 rewinds to 6, so 7 and 8 no longer count.
  expect(findUndone(events.slice(0, 8))).toEqual(
    new Map([
      [3, 7],
      [4, 7],
      [5, 7],
    ]),
  )
  expect(findUndone(events)).toEqual(
    new Map([
      [7, 9],
      [8, 9],
    ]),
  )
})

test('changed fields of a merge', () => {
  const merge = events[4]
  if (merge?.type !== 'step_finished' || !merge.changes[0]) throw new Error('Event 5 is a merge')
  expect(changedFields(merge.changes[0])).toEqual(['status', 'merged_into'])
})
