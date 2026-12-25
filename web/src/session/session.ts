import { useSyncExternalStore } from 'react'
import type { Session } from '@/api/types.ts'

const KEY = 'rewindroom.session'
const listeners = new Set<() => void>()
let session = read()

/** `sessionStorage` is separate for each tab, so one browser can hold an Operator and a Viewer. */
function read(): Session | null {
  try {
    const saved = JSON.parse(sessionStorage.getItem(KEY) ?? 'null') as Session | null
    return saved && Date.parse(saved.expires_at) > Date.now() ? saved : null
  } catch {
    return null
  }
}

function set(next: Session | null) {
  session = next
  if (next) sessionStorage.setItem(KEY, JSON.stringify(next))
  else sessionStorage.removeItem(KEY)
  listeners.forEach((listener) => listener())
}

export const getSession = () => session
export const signInAs = (next: Session) => set(next)
export const signOut = () => set(null)

export const useSession = () =>
  useSyncExternalStore((listener) => {
    listeners.add(listener)
    return () => listeners.delete(listener)
  }, getSession)
