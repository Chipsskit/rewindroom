import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api, ApiError, unwrap } from '@/api/client.ts'
import type { User } from '@/api/types.ts'
import { Alert } from '@/ui/Alert.tsx'
import { Button } from '@/ui/Button.tsx'
import { findRunId, goToRun } from '@/app/address.ts'
import { serverIsAwake } from './server.ts'

/** Signed in, but not in a room yet. */
interface Props {
  user: User
  onNoQuota: (message: string) => void
}

export function Lobby({ user, onNoQuota }: Props) {
  const queryClient = useQueryClient()
  const start = useMutation({
    mutationFn: async () => {
      await queryClient.fetchQuery(serverIsAwake)
      return unwrap(api.POST('/v1/runs'))
    },
    onSuccess: ({ id }) => goToRun(id),
    onError: (error) => {
      if (error instanceof ApiError && error.problem.code === 'QUOTA_EXHAUSTED')
        onNoQuota(error.message)
    },
  })
  const [link, setLink] = useState('')
  const [isWrong, setIsWrong] = useState(false)

  return (
    <div className="grid gap-8">
      {user.role === 'operator' && (
        <section aria-labelledby="start" className="grid justify-items-start gap-3">
          <h2 id="start" className="text-xl font-semibold">
            Start a live run
          </h2>
          <p className="text-soft">
            You get a fresh ledger of 2,000 synthetic loans with mistakes in it. The agent starts
            repairing them at once.
          </p>
          <Button look="primary" disabled={start.isPending} onClick={() => start.mutate()}>
            {start.isPending ? 'Starting' : 'Start run'}
          </Button>
          {start.isError && <Alert>{start.error.message}</Alert>}
        </section>
      )}
      <form
        className="grid gap-2"
        onSubmit={(event) => {
          event.preventDefault()
          const runId = findRunId(link)
          setIsWrong(!runId)
          if (runId) goToRun(runId)
        }}
      >
        <h2 className="text-xl font-semibold">Join a room</h2>
        <label htmlFor="link" className="text-soft">
          Paste the link an Operator copied from their room
        </label>
        <div className="flex flex-wrap gap-2">
          <input
            id="link"
            value={link}
            onChange={(event) => setLink(event.target.value)}
            aria-invalid={isWrong}
            aria-describedby={isWrong ? 'link-problem' : undefined}
            className="min-h-10 min-w-0 flex-1 basis-64 rounded-md border border-soft/60 bg-sheet px-3"
          />
          <Button type="submit">Join room</Button>
        </div>
        {isWrong && (
          <p id="link-problem" role="alert" className="text-stop">
            There is no room in this link. It should contain “?run=” and a long code.
          </p>
        )}
      </form>
    </div>
  )
}
