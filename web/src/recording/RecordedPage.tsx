import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { RunStatus } from '@/room/RunStatus.tsx'
import { Workspace } from '@/room/Workspace.tsx'
import { GoLive } from '@/session/GoLive.tsx'
import { Alert } from '@/ui/Alert.tsx'
import { Button } from '@/ui/Button.tsx'
import { formatLongDate } from '@/ui/format.ts'
import { loadRecording, type Recording } from './recording.ts'
import { usePlayback } from './usePlayback.ts'

/** The first screen. It needs only static files, so it works while the free server sleeps. */
export function RecordedPage() {
  const recording = useQuery({
    queryKey: ['recording'],
    queryFn: loadRecording,
    staleTime: Infinity,
    networkMode: 'always',
    retry: 1,
  })
  if (recording.data) return <Player recording={recording.data} />
  return (
    <main className="mx-auto grid max-w-2xl gap-4 px-4 py-16">
      <h1 className="text-2xl font-bold">RewindRoom</h1>
      {recording.isError ? (
        <>
          <Alert>{recording.error.message}</Alert>
          <GoLive onNoQuota={() => {}} />
        </>
      ) : (
        <output className="text-soft">Loading the recorded run</output>
      )}
    </main>
  )
}

function Player({ recording }: { recording: Recording }) {
  const { state, isPlaying, isOver, round, setIsPlaying, playAgain } = usePlayback(recording)
  const [isGoingLive, setIsGoingLive] = useState(false)
  const [noQuota, setNoQuota] = useState<string | null>(null)

  return (
    <main className="flex h-dvh flex-col overflow-hidden">
      <header className="on-deck bg-deck text-white">
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
          <div className="max-w-prose">
            <h1 className="text-lg font-bold">RewindRoom</h1>
            <p>
              An AI agent repairs a loan ledger. People in the room pause it, correct it, or rewind
              any step.
            </p>
          </div>
          <RunStatus state={state} isRecorded />
          <div className="flex flex-wrap gap-2 md:ml-auto">
            <Button
              look="quiet"
              onClick={() => (isOver ? playAgain() : setIsPlaying(!isPlaying))}
              className="min-w-32"
            >
              {isOver ? 'Play again' : isPlaying ? 'Stop playback' : 'Go on playing'}
            </Button>
            <Button
              look="deck"
              aria-expanded={isGoingLive}
              onClick={() => {
                setNoQuota(null)
                setIsGoingLive(!isGoingLive)
              }}
            >
              Run live
            </Button>
          </div>
        </div>
        <p className="border-t border-white/15 px-4 py-1.5 text-deck-soft">
          <strong className="font-semibold text-white">
            Recorded run, captured on {formatLongDate(recording.capturedAt)}.
          </strong>{' '}
          Model: {state.model}. A script played the people, and waiting times are shortened.
        </p>
      </header>
      {noQuota && (
        <div className="px-3 pt-3">
          <Alert>{noQuota} You are watching the recorded run instead.</Alert>
        </div>
      )}
      {isGoingLive && (
        <div className="max-h-[70dvh] shrink-0 overflow-auto border-b border-rule bg-sheet px-4 py-5">
          <GoLive
            onNoQuota={(message) => {
              setNoQuota(message)
              setIsGoingLive(false)
              playAgain()
            }}
          />
        </div>
      )}
      <Workspace
        key={round}
        state={state}
        readOnlyBecause="This is a recorded run. Press “Run live” to correct a loan yourself."
      />
    </main>
  )
}
