import type { LedgerRow, Loan, RoomEvent, RowChange, RunView } from '@/api/types.ts'

/** Everything the screen shows about a run. It is built only from a starting ledger and events. */
export interface RoomState {
  readonly id: string
  readonly model: string
  readonly status: RunView['status']
  readonly pauseRequested: boolean
  readonly head: number
  readonly rows: ReadonlyMap<string, LedgerRow>
  readonly events: readonly RoomEvent[]
}

export const changesOf = (event: RoomEvent): readonly RowChange[] =>
  'changes' in event ? event.changes : []

/** `events` is the history from the first one. It may be newer than the snapshot. */
export function openRoom(view: RunView, events: readonly RoomEvent[]): RoomState {
  const state: RoomState = {
    id: view.id,
    model: view.model,
    status: view.status,
    pauseRequested: view.pause_requested,
    head: view.head_seq,
    rows: new Map(view.rows.map((row) => [row.loan.loan_id, row])),
    events: events.filter((event) => event.seq <= view.head_seq),
  }
  return events.reduce(applyEvent, state)
}

/**
 * The next state after one event. Live rooms, recorded runs and tests all use this one function.
 * An event that is already in the state, or that does not fit yet, changes nothing.
 */
export function applyEvent(state: RoomState, event: RoomEvent): RoomState {
  if (event.seq !== state.head + 1) return state
  const changes = changesOf(event)
  let rows = state.rows
  if (changes.length > 0) {
    const next = new Map(rows) // a known key keeps its place, so the ledger stays sorted
    for (const { after } of changes) next.set(after.loan.loan_id, after)
    rows = next
  }
  return {
    ...state,
    ...statusAfter(event),
    head: event.seq,
    rows,
    events: [...state.events, event],
  }
}

function statusAfter(event: RoomEvent): Partial<RoomState> {
  switch (event.type) {
    case 'run_started':
    case 'resumed':
      return { status: 'running', pauseRequested: false }
    case 'pause_requested':
      return { pauseRequested: true }
    case 'paused':
    case 'rewound':
      return { status: 'paused', pauseRequested: false }
    case 'run_finished':
      return { status: 'finished', pauseRequested: false }
    case 'step_finished':
    case 'corrected':
      return {}
  }
}

/** The ledger as it was right after event `seq`: the newer changes are taken back, newest first. */
export function rowsAt(state: RoomState, seq: number): ReadonlyMap<string, LedgerRow> {
  const rows = new Map(state.rows)
  for (const event of state.events.toReversed()) {
    if (event.seq <= seq) break
    for (const { before } of changesOf(event)) rows.set(before.loan.loan_id, before)
  }
  return rows
}

/** Which events no longer count because of a rewind, and the number of the rewind that undid them. */
export function findUndone(events: readonly RoomEvent[]): ReadonlyMap<number, number> {
  const undone = new Map<number, number>()
  const history = new Map<number, ReadonlyMap<number, number>>() // what was undone after each event
  for (const event of events) {
    if (event.type === 'rewound') {
      // Everything is again as it was after `to_seq`, including older rewinds that had been taken back.
      const then = history.get(event.to_seq) ?? new Map<number, number>()
      undone.clear()
      then.forEach((by, seq) => undone.set(seq, by))
      for (const later of events) {
        if (later.seq <= event.to_seq) continue
        if (later.seq >= event.seq) break
        const isKept =
          later.type === 'corrected' &&
          later.changes.some(({ after }) => event.kept.includes(after.loan.loan_id))
        // Pausing and resuming changed no data, so there is nothing to undo about them.
        const isWork = 'changes' in later
        if (isWork && !isKept) undone.set(later.seq, event.seq)
      }
    }
    history.set(event.seq, new Map(undone))
  }
  return undone
}

export type LoanField = keyof Loan

export function changedFields({ before, after }: RowChange): LoanField[] {
  return (Object.keys(after.loan) as LoanField[]).filter(
    (field) => before.loan[field] !== after.loan[field],
  )
}
