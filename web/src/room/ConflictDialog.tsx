import { useEffect, useRef, useState } from 'react'
import type { Resolution, RowConflict } from '@/api/types.ts'
import { Button } from '@/ui/Button.tsx'
import { formatTime } from '@/ui/format.ts'
import { FIELD_LABELS, formatField } from './describe.ts'
import { changedFields } from './state.ts'

interface Props {
  toSeq: number
  conflicts: readonly RowConflict[]
  isPending: boolean
  onDecide: (resolutions: Resolution[]) => void
  onCancel: () => void
}

/** A rewind would erase what people did. Nothing is chosen in advance, because either choice loses something. */
export function ConflictDialog({ toSeq, conflicts, isPending, onDecide, onCancel }: Props) {
  const ref = useRef<HTMLDialogElement>(null)
  const [choices, setChoices] = useState<Record<string, Resolution['action']>>({})
  useEffect(() => ref.current?.showModal(), [])

  const resolutions = conflicts.flatMap(({ loan_id }) => {
    const action = choices[loan_id]
    return action ? [{ loan_id, action }] : []
  })

  return (
    <dialog
      ref={ref}
      onCancel={onCancel}
      onClose={onCancel}
      aria-labelledby="conflict-title"
      className="m-auto w-[min(42rem,calc(100vw-2rem))] rounded-lg bg-sheet p-5 text-ink backdrop:bg-ink/60"
    >
      <h2 id="conflict-title" className="text-xl font-semibold">
        People edited {conflicts.length === 1 ? 'a loan' : `${conflicts.length} loans`} after step{' '}
        {toSeq}
      </h2>
      <p className="mt-1 text-soft">
        Rewinding would erase their work. Choose what happens to each loan.
      </p>
      <form
        onSubmit={(event) => {
          event.preventDefault()
          onDecide(resolutions)
        }}
      >
        {conflicts.map((conflict) => (
          <fieldset key={conflict.loan_id} className="mt-4 border-t border-rule pt-3">
            <legend className="float-left mb-2 w-full">
              <span className="figures font-semibold">{conflict.loan_id}</span>, edited by{' '}
              <span className="font-semibold text-person">{conflict.edited_by}</span> at{' '}
              {formatTime(conflict.edited_at)}
            </legend>
            <div className="clear-left grid gap-2 sm:grid-cols-2">
              {(['keep', 'restore'] as const).map((action) => (
                <label
                  key={action}
                  className="rounded-md border border-soft/60 p-3 has-checked:border-ink has-checked:bg-desk has-checked:ring-1 has-checked:ring-ink"
                >
                  <input
                    type="radio"
                    required
                    name={conflict.loan_id}
                    checked={choices[conflict.loan_id] === action}
                    onChange={() => setChoices({ ...choices, [conflict.loan_id]: action })}
                    className="mr-2"
                  />
                  <span className="font-semibold">
                    {action === 'keep'
                      ? `Keep ${conflict.edited_by}’s version`
                      : `Restore step ${toSeq}`}
                  </span>
                  <Values conflict={conflict} side={action === 'keep' ? 'current' : 'target'} />
                </label>
              ))}
            </div>
          </fieldset>
        ))}
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          <Button onClick={onCancel}>Cancel</Button>
          <Button
            look="rewind"
            type="submit"
            disabled={isPending || resolutions.length < conflicts.length}
          >
            Rewind to step {toSeq}
          </Button>
        </div>
      </form>
    </dialog>
  )
}

function Values({ conflict, side }: { conflict: RowConflict; side: 'current' | 'target' }) {
  const fields = changedFields({ before: conflict.target, after: conflict.current })
  return (
    <span className="mt-1 grid grid-cols-2 gap-x-2">
      {fields
        .filter((field) => field in FIELD_LABELS)
        .map((field) => (
          <span key={field} className="contents">
            <span className="text-soft">{FIELD_LABELS[field]}</span>
            <span className="text-right figures">{formatField(conflict[side].loan, field)}</span>
          </span>
        ))}
    </span>
  )
}
