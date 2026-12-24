import { useQuery } from '@tanstack/react-query'
import { api } from '@/api/client.ts'

/** A placeholder that proves the parts are connected. The recorded run replaces it. */
export function App() {
  const health = useQuery({
    queryKey: ['health'],
    queryFn: async () => {
      const { data } = await api.GET('/healthz')
      if (!data) throw new Error('The API did not answer as expected')
      return data
    },
  })
  const state = health.isSuccess ? 'ready' : health.isError ? 'not reachable' : 'checking'

  return (
    <main className="p-8">
      <h1 className="text-2xl font-semibold">RewindRoom</h1>
      <output>API: {state}</output>
    </main>
  )
}
