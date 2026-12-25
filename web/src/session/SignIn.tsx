import { useMutation, useQueryClient } from '@tanstack/react-query'
import { api, unwrap } from '@/api/client.ts'
import { Alert } from '@/ui/Alert.tsx'
import { serverIsAwake } from './server.ts'
import { signInAs } from './session.ts'

/** Public on purpose. The accounts guard nothing but synthetic data, and the API says the same. */
const PASSWORD = 'rewind-demo'
const ACCOUNTS = [
  { name: 'Asha', role: 'Operator', can: 'Start, pause, correct and rewind' },
  { name: 'Kabir', role: 'Operator', can: 'Start, pause, correct and rewind' },
  { name: 'Meera', role: 'Viewer', can: 'Watch the room' },
  { name: 'Tomas', role: 'Viewer', can: 'Watch the room' },
]

export function SignIn() {
  const queryClient = useQueryClient()
  const signIn = useMutation({
    mutationFn: async (name: string) => {
      await queryClient.fetchQuery(serverIsAwake)
      return unwrap(
        api.POST('/v1/sessions', {
          body: { email: `${name.toLowerCase()}@demo.example`, password: PASSWORD },
        }),
      )
    },
    onSuccess: signInAs,
  })

  return (
    <section aria-labelledby="sign-in" className="grid gap-3">
      <h2 id="sign-in" className="text-xl font-semibold">
        Choose who you are
      </h2>
      <p className="text-soft">
        Demo accounts, one click each. Open a second tab to be two people at once.
      </p>
      <ul className="grid gap-2 sm:grid-cols-2">
        {ACCOUNTS.map(({ name, role, can }) => (
          <li key={name}>
            <button
              type="button"
              disabled={signIn.isPending}
              onClick={() => signIn.mutate(name)}
              className="w-full rounded-md border border-soft/60 bg-sheet px-4 py-3 text-left hover:border-ink"
            >
              <span className="font-semibold">{name}</span>, {role}
              <span className="block text-soft">{can}</span>
            </button>
          </li>
        ))}
      </ul>
      {signIn.isPending && <output className="text-soft">Signing in as {signIn.variables}</output>}
      {signIn.isError && <Alert>{signIn.error.message}</Alert>}
    </section>
  )
}
