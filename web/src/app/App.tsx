import type { ReactNode } from 'react'
import { RoomPage } from '@/room/RoomPage.tsx'
import { signOut, useSession } from '@/session/session.ts'
import { SignIn } from '@/session/SignIn.tsx'
import { useRunId } from './address.ts'
import { Lobby } from './Lobby.tsx'

export function App() {
  const session = useSession()
  const runId = useRunId()

  if (session && runId) return <RoomPage key={runId} runId={runId} session={session} />

  return (
    <Entrance>
      {session ? (
        <>
          <p className="mb-6">
            You are {session.user.name}.{' '}
            <button type="button" onClick={signOut} className="underline underline-offset-4">
              Switch account
            </button>
          </p>
          <Lobby user={session.user} />
        </>
      ) : (
        <SignIn />
      )}
    </Entrance>
  )
}

function Entrance({ children }: { children: ReactNode }) {
  return (
    <main className="mx-auto max-w-2xl px-4 py-10 sm:py-16">
      <h1 className="text-4xl font-bold tracking-tight">RewindRoom</h1>
      <p className="mt-3 mb-10 max-w-prose text-lg text-soft">
        An agent repairs a loan ledger while you watch. Pause it, correct it, or rewind the data to
        any earlier step.
      </p>
      {children}
      <p className="mt-12 border-t border-rule pt-4 text-soft">
        All loans are synthetic. Runs are deleted after a day.
      </p>
    </main>
  )
}
