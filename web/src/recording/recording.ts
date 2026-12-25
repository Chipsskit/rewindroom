import type { Loan, RoomEvent } from '@/api/types.ts'
import { applyEvent, type RoomState } from '@/room/state.ts'
import url from './run.json?url'

/** Written by `make capture-run`. */
interface RecordingFile {
  captured_at: string
  model: string
  fields: (keyof Loan)[]
  loans: unknown[][]
  events: RoomEvent[]
}

export interface Recording {
  capturedAt: string
  /** The room right after the run started. */
  start: RoomState
  /** What happened after that. */
  events: readonly RoomEvent[]
}

export async function loadRecording(): Promise<Recording> {
  const response = await fetch(url)
  if (!response.ok) throw new Error('The recorded run could not be loaded.')
  return readRecording((await response.json()) as RecordingFile)
}

export function readRecording(file: RecordingFile): Recording {
  const loans = file.loans.map(
    (values) => Object.fromEntries(file.fields.map((field, i) => [field, values[i]])) as Loan,
  )
  const empty: RoomState = {
    id: 'recording',
    model: file.model,
    status: 'running',
    pauseRequested: false,
    head: 0,
    rows: new Map(loans.map((loan) => [loan.loan_id, { loan, version: 1, person_seq: null }])),
    events: [],
  }
  const [first, ...events] = file.events
  if (!first) throw new Error('The recorded run is empty.')
  return { capturedAt: file.captured_at, start: applyEvent(empty, first), events }
}

/** How long to wait before showing an event. What people do gets more time, because it is what to look at. */
export const pauseBefore = (event: RoomEvent, last: RoomEvent | undefined) =>
  event.type === 'step_finished' && last?.type !== 'corrected' && last?.type !== 'rewound'
    ? 1_100
    : 1_900
