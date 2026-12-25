import { RecordedPage } from '@/recording/RecordedPage.tsx'
import { RoomPage } from '@/room/RoomPage.tsx'
import { ServerStatus } from '@/session/GoLive.tsx'
import { useSession } from '@/session/session.ts'
import { SignIn } from '@/session/SignIn.tsx'
import { goToRun, useRunId } from './address.ts'

export function App() {
  const session = useSession()
  const runId = useRunId()

  if (!runId) return <RecordedPage />
  if (!session) return <Invitation />
  return <RoomPage key={runId} runId={runId} session={session} />
}

/** Somebody opened a room link and is not signed in yet. */
function Invitation() {
  return (
    <main className="mx-auto grid max-w-2xl gap-6 px-4 py-10 sm:py-16">
      <div>
        <h1 className="text-3xl font-bold">Join a live room</h1>
        <p className="mt-2 max-w-prose text-lg text-soft">
          In RewindRoom, an AI agent repairs a loan ledger while people watch, correct it, and
          rewind it.
        </p>
      </div>
      <ServerStatus />
      <SignIn />
      <p className="border-t border-rule pt-4 text-soft">
        All loans are synthetic. Runs are deleted after a day.{' '}
        <button
          type="button"
          onClick={() => goToRun(null)}
          className="text-ink underline underline-offset-4"
        >
          Watch the recorded run instead
        </button>
      </p>
    </main>
  )
}
