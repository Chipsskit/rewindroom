import type { ReactNode } from 'react'

/** Something was refused or failed. It says what, and what to do next. */
export function Alert({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="rounded-md bg-stop-wash px-3 py-2 text-stop">
      {children}
    </p>
  )
}
