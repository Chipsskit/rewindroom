import { useEffect, useReducer, useState } from 'react'
import { applyEvent, type RoomState } from '@/room/state.ts'
import { pauseBefore, type Recording } from './recording.ts'

/** Plays the events one by one, through the same function as a live room. */
export function usePlayback({ start, events }: Recording) {
  const [state, next] = useReducer(
    (now: RoomState, event: Recording['events'][number] | 'again') =>
      event === 'again' ? start : applyEvent(now, event),
    start,
  )
  const [isPlaying, setIsPlaying] = useState(true)
  const [round, setRound] = useState(0)
  const upcoming = events[state.events.length - start.events.length]

  useEffect(() => {
    if (!isPlaying || !upcoming) return
    const timer = setTimeout(() => next(upcoming), pauseBefore(upcoming, state.events.at(-1)))
    return () => clearTimeout(timer)
  }, [isPlaying, upcoming, state.events])

  return {
    state,
    isPlaying,
    isOver: !upcoming,
    /** Counts the times it started over. */
    round,
    setIsPlaying,
    playAgain: () => {
      next('again')
      setIsPlaying(true)
      setRound((count) => count + 1)
    },
  }
}
