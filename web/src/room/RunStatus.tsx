import { useEffect, useState } from 'react'
import { describe, describeCall } from './describe.ts'
import type { RoomState } from './state.ts'

/** A step usually takes about 2 seconds. After this long without one, the page says why. */
const SLOW_AFTER_MS = 6000

/**
 * `isRecorded`: nobody can act on a recording, so it gives no advice about what to press.
 * `isConnected`: the room is live, so silence means a slow model and not a lost connection.
 */
export function RunStatus({
  state,
  isRecorded = false,
  isConnected = false,
}: {
  state: RoomState
  isRecorded?: boolean
  isConnected?: boolean
}) {
  const isSlow = useIsSlow(state.head, isConnected && state.status === 'running')
  const last = state.events.at(-1)
  const next = last?.type === 'paused' ? last.next_step : null
  const [label, detail] = state.pauseRequested
    ? ['Pausing', 'The current step finishes first']
    : state.status === 'running'
      ? ['Running', isSlow ? 'Waiting for the AI model, slow at times' : 'The agent is at work']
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

/** True when nothing has happened since event `head` for a while. */
function useIsSlow(head: number, isWatching: boolean) {
  const [slowHead, setSlowHead] = useState<number | null>(null)
  useEffect(() => {
    if (!isWatching) return
    const timer = setTimeout(() => setSlowHead(head), SLOW_AFTER_MS)
    return () => clearTimeout(timer)
  }, [head, isWatching])
  return isWatching && slowHead === head
}

const pausedBecause = (last: RoomState['events'][number] | undefined) =>
  last?.type === 'paused' ? describe(last).title : 'Resume, or rewind to an earlier step'
