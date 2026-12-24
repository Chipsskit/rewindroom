import createClient from 'openapi-fetch'
import type { paths } from './schema.d.ts'

/** Every path, body and answer is typed from the API's own description. `make types` updates it. */
export const api = createClient<paths>({
  baseUrl: import.meta.env.VITE_API_URL ?? window.location.origin,
  // Looked up at each call, so tests can replace it.
  fetch: (request) => globalThis.fetch(request),
})
