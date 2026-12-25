import { useSyncExternalStore } from 'react'

const UUID = /[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}/i

/** The run in the address, `/?run=...`. One parameter needs no router. */
const read = () => UUID.exec(new URLSearchParams(window.location.search).get('run') ?? '')?.[0]

export const findRunId = (text: string) => UUID.exec(text)?.[0]

export function goToRun(runId: string | null) {
  window.history.pushState(null, '', runId ? `/?run=${runId}` : '/')
  window.dispatchEvent(new PopStateEvent('popstate'))
}

export const useRunId = () =>
  useSyncExternalStore((listener) => {
    window.addEventListener('popstate', listener)
    return () => window.removeEventListener('popstate', listener)
  }, read)
