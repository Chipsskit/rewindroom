import { describe, describeCall } from './describe.ts'
import type { RoomState } from './state.ts'

/** `isRecorded`: nobody can act on a recording, so it gives no advice about what to press. */
export function RunStatus({
  state,
  isRecorded = false,
}: {
  state: RoomState
  isRecorded?: boolean
}) {
  const last = state.events.at(-1)
  const next = last?.type === 'paused' ? last.next_step : null
  const [label, detail] = state.pauseRequested
    ? ['Pausing', 'The current step finishes first']
    : state.status === 'running'
      ? ['Running', 'The agent is at work']
      : state.status === 'finished'
        ? [
            'Finished',
            isRecorded ? 'The recording ends here' : 'Rewind to go on from an earlier step',
          ]
        : [
            'Paused',
            next
              ? `Next: ${describeCall(next.tool, next.arguments)}`
              : isRecorded && last
                ? describe(last).title
                : pausedBecause(last),
          ]
  return (
    <output aria-label="Run">
      <span className="text-lg font-semibold">{label}</span>
      <span className="block text-deck-soft">{detail}</span>
    </output>
  )
}

const pausedBecause = (last: RoomState['events'][number] | undefined) =>
  last?.type === 'paused' ? describe(last).title : 'Resume, or rewind to an earlier step'
