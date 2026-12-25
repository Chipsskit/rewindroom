import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { api, ApiError, unwrap } from '@/api/client.ts'
import type { Session, User } from '@/api/types.ts'
import { goToRun } from '@/app/address.ts'
import { signOut } from '@/session/session.ts'
import { Alert } from '@/ui/Alert.tsx'
import { Button } from '@/ui/Button.tsx'
import type { Link } from './connection.ts'
import { RunStatus } from './RunStatus.tsx'
import type { RoomState } from './state.ts'
import { useRoom } from './useRoom.ts'
import { Workspace } from './Workspace.tsx'

export function RoomPage({ runId, session }: { runId: string; session: Session }) {
  const { room, link, people } = useRoom(runId, session.token)

  if (room.isError)
    return (
      <main className="mx-auto grid max-w-xl justify-items-start gap-4 px-4 py-16">
        <h1 className="text-2xl font-semibold">This room cannot be opened</h1>
        <Alert>{room.error.message}</Alert>
        <div className="flex gap-2">
          <Button look="primary" onClick={() => void room.refetch()}>
            Try again
          </Button>
          <Button onClick={() => goToRun(null)}>Leave the room</Button>
        </div>
      </main>
    )
  if (!room.data) return <output className="block p-10 text-soft">Opening the room</output>
  return <Room state={room.data} link={link} people={people} user={session.user} />
}

function Room(props: RoomProps) {
  return (
    <main className="flex h-dvh flex-col overflow-hidden">
      <Deck {...props} />
      <Workspace
        state={props.state}
        readOnlyBecause={
          props.user.role === 'operator' ? null : 'Only an Operator can correct a loan.'
        }
      />
    </main>
  )
}

interface RoomProps {
  state: RoomState
  link: Link
  people: User[]
  user: User
}

/** Who is here, what state the run is in, and the controls. */
function Deck({ state, link, people, user }: RoomProps) {
  const [isCopied, setIsCopied] = useState(false)
  const params = { path: { run_id: state.id } }
  const pause = useMutation({
    mutationFn: () => unwrap(api.POST('/v1/runs/{run_id}/pause', { params })),
  })
  const resume = useMutation({
    mutationFn: () => unwrap(api.POST('/v1/runs/{run_id}/resume', { params })),
  })
  const error = pause.error ?? resume.error
  const last = state.events.at(-1)
  const hasNoQuota =
    (last?.type === 'paused' && last.reason === 'quota_exhausted') ||
    (error instanceof ApiError && error.problem.code === 'QUOTA_EXHAUSTED')
  const isScripted = state.model.startsWith('stand-in')

  return (
    <header className="on-deck bg-deck text-white">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3 max-md:gap-y-1">
        <div>
          <h1 className="text-lg font-bold">
            <button type="button" onClick={() => goToRun(null)} className="hover:underline">
              RewindRoom
            </button>
          </h1>
          <p className="text-deck-soft">
            Live. {isScripted ? 'Scripted demo agent, no AI' : `Model: ${state.model}`}
          </p>
        </div>
        <RunStatus state={state} isConnected={link === 'live'} />
        {user.role === 'operator' && (
          <div className="flex gap-2">
            {state.status === 'running' ? (
              <Button
                look="deck"
                disabled={state.pauseRequested || pause.isPending}
                onClick={() => {
                  resume.reset()
                  pause.mutate()
                }}
              >
                Pause
              </Button>
            ) : (
              <Button
                look="deck"
                disabled={state.status === 'finished' || resume.isPending}
                onClick={() => {
                  pause.reset()
                  resume.mutate()
                }}
              >
                Resume
              </Button>
            )}
          </div>
        )}
        {hasNoQuota && (
          <Button look="deck" onClick={() => goToRun(null)}>
            Watch the recorded run
          </Button>
        )}
        <div className="flex flex-wrap items-center gap-x-4 md:ml-auto md:gap-y-2">
          {link !== 'live' && (
            <output className="font-semibold text-person-wash">
              {link === 'connecting' ? 'Connecting' : 'Connection lost. Reconnecting'}
            </output>
          )}
          <ul aria-label="In this room" className="flex flex-wrap gap-x-4">
            {people.map((person) => (
              <li key={person.id}>
                {person.name}
                {person.id === user.id && ' (you)'}
                <span className="text-deck-soft">
                  , {person.role === 'operator' ? 'Operator' : 'Viewer'}
                </span>
              </li>
            ))}
          </ul>
          <button
            type="button"
            className="min-h-10 underline underline-offset-4"
            onClick={() =>
              void navigator.clipboard
                .writeText(window.location.href)
                .then(() => setIsCopied(true))
                .catch(() => window.prompt('Copy this link', window.location.href))
            }
          >
            {isCopied ? 'Link copied' : 'Copy room link'}
          </button>
          <button type="button" onClick={signOut} className="min-h-10 underline underline-offset-4">
            Switch account
          </button>
        </div>
      </div>
      {error && (
        <div className="px-4 pb-3">
          <Alert>{error.message}</Alert>
        </div>
      )}
    </header>
  )
}
