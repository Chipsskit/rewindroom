import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Alert } from '@/ui/Alert.tsx'
import { Lobby } from './Lobby.tsx'
import { serverIsAwake } from './server.ts'
import { signOut, useSession } from './session.ts'
import { SignIn } from './SignIn.tsx'

/** The way from the recording into a live room: wake the server, choose an account, start or join. */
export function GoLive({ onNoQuota }: { onNoQuota: (message: string) => void }) {
  const session = useSession()
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => ref.current?.focus(), [])

  return (
    <section ref={ref} tabIndex={-1} aria-label="Go live" className="grid gap-4 outline-none">
      <ServerStatus />
      {session ? (
        <>
          <p>
            You are {session.user.name}.{' '}
            <button type="button" onClick={signOut} className="underline underline-offset-4">
              Switch account
            </button>
          </p>
          <Lobby user={session.user} onNoQuota={onNoQuota} />
        </>
      ) : (
        <SignIn />
      )}
    </section>
  )
}

/** Wakes the server as soon as it is on the page. Says something only when that takes a while. */
export function ServerStatus() {
  const server = useQuery(serverIsAwake)
  const [isSlow, setIsSlow] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setIsSlow(true), 1_500)
    return () => clearTimeout(timer)
  }, [])

  if (server.isError)
    return <Alert>The server did not wake up. Reload the page to try again.</Alert>
  if (!isSlow) return null
  return (
    <output className="font-semibold">
      {server.isSuccess
        ? 'The server is awake.'
        : 'Waking the free server. This takes about a minute. You can already choose an account.'}
    </output>
  )
}
