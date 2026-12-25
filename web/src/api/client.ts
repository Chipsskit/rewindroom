import createClient, { type Middleware } from 'openapi-fetch'
import { getSession, signOut } from '@/session/session.ts'
import type { paths } from './schema.d.ts'
import type { Problem } from './types.ts'

const baseUrl: string = import.meta.env.VITE_API_URL ?? window.location.origin

const authorize: Middleware = {
  onRequest({ request }) {
    const session = getSession()
    if (session) request.headers.set('Authorization', `Bearer ${session.token}`)
    return request
  },
  onResponse({ response, schemaPath }) {
    // A wrong password is also a 401, and there is nobody to sign out then.
    if (response.status === 401 && schemaPath !== '/v1/sessions') signOut()
  },
}

/** Every path, body and answer is typed from the API's own description. `make types` updates it. */
export const api = createClient<paths>({
  baseUrl,
  // Looked up at each call, so tests can replace it.
  fetch: (request) => globalThis.fetch(request),
})
api.use(authorize)

export const roomSocketUrl = (runId: string) =>
  `${baseUrl.replace(/^http/, 'ws')}/v1/runs/${runId}/ws`

/** A refusal with a reason the page can act on. */
export class ApiError extends Error {
  readonly problem: Problem
  constructor(problem: Problem) {
    super(problem.message)
    this.problem = problem
  }
}

interface Answer<T> {
  data?: T
  error?: unknown
  response: Response
}

/** Returns the data, or throws. Then TanStack Query and the forms have one way to handle failure. */
export async function unwrap<T>(answer: Promise<Answer<T>>): Promise<T> {
  let result: Answer<T>
  try {
    result = await answer
  } catch (cause) {
    throw new Error('The server cannot be reached. Check your connection and try again.', { cause })
  }
  if (result.response.ok) return result.data as T
  if (isProblem(result.error)) throw new ApiError(result.error)
  throw new Error(`The server answered with an error (${result.response.status}). Try again.`)
}

const isProblem = (value: unknown): value is Problem =>
  typeof value === 'object' && value !== null && 'code' in value && 'message' in value
