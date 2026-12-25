import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api, roomSocketUrl, unwrap } from '@/api/client.ts'
import type { User } from '@/api/types.ts'
import { signOut } from '@/session/session.ts'
import { connectRoom, type Link } from './connection.ts'
import { applyEvent, openRoom, type RoomState } from './state.ts'

/** One run, kept up to date by the WebSocket. TanStack Query holds the state, so there is no second store. */
export function useRoom(runId: string, token: string) {
  const queryClient = useQueryClient()
  const [link, setLink] = useState<Link>('connecting')
  const [people, setPeople] = useState<User[]>([])

  const room = useQuery({
    queryKey: ['room', runId],
    queryFn: async () => {
      const params = { path: { run_id: runId } }
      const view = await unwrap(api.GET('/v1/runs/{run_id}', { params }))
      // Asked second, so the history always reaches at least as far as the snapshot.
      const events = await unwrap(api.GET('/v1/runs/{run_id}/events', { params }))
      return openRoom(view, events)
    },
    staleTime: Infinity, // events keep it fresh. Loading it again would only waste the free server's data
    gcTime: 0,
    retry: false,
  })

  const isLoaded = room.isSuccess
  useEffect(() => {
    if (!isLoaded) return
    const key = ['room', runId]
    return connectRoom({
      url: roomSocketUrl(runId),
      token,
      getHead: () => queryClient.getQueryData<RoomState>(key)?.head ?? 0,
      onEvent: (event) =>
        queryClient.setQueryData<RoomState>(key, (state) => state && applyEvent(state, event)),
      onPresence: setPeople,
      onLink: setLink,
      onRefused: (why) => {
        if (why === 'not_signed_in') signOut()
      },
    })
  }, [isLoaded, runId, token, queryClient])

  return { room, link, people }
}
