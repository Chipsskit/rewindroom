import type { ButtonHTMLAttributes } from 'react'

const LOOKS = {
  primary: 'bg-ink text-white hover:bg-deck disabled:bg-soft/50',
  plain: 'border border-soft/60 bg-sheet hover:border-ink disabled:text-soft/70',
  deck: 'bg-white text-deck hover:bg-desk disabled:bg-deck-soft/40 disabled:text-deck-soft',
  quiet: 'border border-deck-soft text-white hover:border-white',
  rewind: 'bg-rewind text-white hover:bg-rewind/85 disabled:bg-soft/50',
}

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  look?: keyof typeof LOOKS
}

export function Button({ look = 'plain', className = '', ...props }: Props) {
  return (
    <button
      type="button"
      {...props}
      className={`min-h-10 rounded-md px-3.5 py-1.5 font-semibold whitespace-nowrap disabled:cursor-not-allowed ${LOOKS[look]} ${className}`}
    />
  )
}
