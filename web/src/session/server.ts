import { queryOptions } from '@tanstack/react-query'
import { api, unwrap } from '@/api/client.ts'

const EVERY = 3_000

/**
 * Asks until the server answers. A sleeping free server needs about a minute to start, and refuses or
 * holds requests until then. Whoever needs the server waits for this one question.
 */
export const serverIsAwake = queryOptions({
  queryKey: ['server'],
  queryFn: () => unwrap(api.GET('/healthz')),
  retry: 40,
  retryDelay: EVERY,
  networkMode: 'always',
  staleTime: 10 * 60_000, // it falls asleep after 15 minutes without a visitor
})
