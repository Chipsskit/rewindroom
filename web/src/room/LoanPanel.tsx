import { useMutation } from '@tanstack/react-query'
import { useEffect, useId, useState, type ReactNode } from 'react'
import { api, ApiError, unwrap } from '@/api/client.ts'
import type { LedgerRow, Loan, LoanPatch } from '@/api/types.ts'
import { Alert } from '@/ui/Alert.tsx'
import { Button } from '@/ui/Button.tsx'
import { formatAmount, formatDate, parseAmount } from '@/ui/format.ts'

const CURRENCIES = ['INR', 'USD', 'SGD', 'EUR'] as const
type Field = 'currency' | 'outstanding_minor' | 'disbursed_on' | 'matures_on'
type Edits = Partial<Record<Field, string>>

interface Props {
  runId: string
  row: LedgerRow
  /** Why the loan can only be read here, or null when it can be corrected. */
  readOnlyBecause: string | null
  onClose: () => void
}

export function LoanPanel({ runId, row, readOnlyBecause, onClose }: Props) {
  const { loan } = row
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <aside
      aria-label={`Loan ${loan.loan_id}`}
      className="flex flex-col gap-5 overflow-auto border-rule bg-sheet p-4 max-lg:absolute max-lg:inset-0 max-lg:z-20 lg:w-88 lg:border-l"
    >
      <div className="flex items-start justify-between gap-2">
        <h2 className="text-xl font-semibold">
          <span className="figures">{loan.loan_id}</span>
          <span className="block text-base font-normal">{loan.borrower}</span>
        </h2>
        {/* The person asked for this panel, so the keyboard should continue in it. */}
        {/* oxlint-disable-next-line jsx-a11y/no-autofocus */}
        <Button onClick={onClose} autoFocus>
          Close
        </Button>
      </div>
      <blockquote className="border-l-4 border-rule pl-3">{loan.note}</blockquote>
      <Sum loan={loan} />
      {readOnlyBecause === null ? (
        <CorrectionForm runId={runId} row={row} />
      ) : (
        <>
          <dl className="grid grid-cols-2 gap-y-1">
            <Fact label="Disbursed" value={formatDate(loan.disbursed_on)} />
            <Fact label="Matures" value={formatDate(loan.matures_on)} />
          </dl>
          <p className="text-soft">{readOnlyBecause}</p>
        </>
      )}
    </aside>
  )
}

/** The evidence for a wrong balance, written as the sum it should be. */
function Sum({ loan }: { loan: Loan }) {
  const show = (minor: number) => formatAmount(minor, loan.currency)
  const due = loan.principal_minor + loan.charges_minor - loan.repaid_minor
  return (
    <dl className="grid grid-cols-2 gap-y-1">
      <Fact label="Principal" value={show(loan.principal_minor)} />
      <Fact label="+ Charges" value={show(loan.charges_minor)} />
      <Fact label="− Repaid" value={show(loan.repaid_minor)} />
      <Fact label="= Should be" value={show(due)} />
      <Fact
        label={`Outstanding, ${loan.currency}`}
        value={show(loan.outstanding_minor)}
        isWrong={due !== loan.outstanding_minor}
      />
    </dl>
  )
}

const Fact = ({ label, value, isWrong }: { label: string; value: string; isWrong?: boolean }) => (
  <>
    <dt className="text-soft">{label}</dt>
    <dd className={`text-right figures ${isWrong ? 'font-semibold text-stop' : ''}`}>{value}</dd>
  </>
)

function CorrectionForm({ runId, row }: { runId: string; row: LedgerRow }) {
  const id = useId()
  const [edits, setEdits] = useState<Edits>({})
  // The version the person has seen. It follows the live row only while nothing is typed.
  const [seen, setSeen] = useState(row)
  if (Object.keys(edits).length === 0 && seen !== row) setSeen(row)

  const save = useMutation({
    mutationFn: (patch: LoanPatch) =>
      unwrap(
        api.POST('/v1/runs/{run_id}/corrections', {
          params: { path: { run_id: runId } },
          body: { loan_id: seen.loan.loan_id, expected_version: seen.version, patch },
        }),
      ),
    onSuccess: () => setEdits({}),
    onError: (error) => {
      // Keep what was typed and show the newer loan below it. Saving again is then a decision, not an accident.
      if (error instanceof ApiError && error.problem.code === 'VERSION_CONFLICT')
        setSeen(error.problem.current)
    },
  })

  const values: Record<Field, string> = {
    currency: seen.loan.currency,
    outstanding_minor: (seen.loan.outstanding_minor / 100).toFixed(2),
    disbursed_on: seen.loan.disbursed_on,
    matures_on: seen.loan.matures_on,
    ...edits,
  }
  const amount = parseAmount(values.outstanding_minor)
  const patch: LoanPatch = {}
  if (values.currency !== seen.loan.currency) patch.currency = values.currency as Loan['currency']
  if (amount !== null && amount !== seen.loan.outstanding_minor) patch.outstanding_minor = amount
  if (values.disbursed_on && values.disbursed_on !== seen.loan.disbursed_on)
    patch.disbursed_on = values.disbursed_on
  if (values.matures_on && values.matures_on !== seen.loan.matures_on)
    patch.matures_on = values.matures_on
  const hasChanges = Object.keys(patch).length > 0

  const field = (name: Field) => ({
    id: `${id}-${name}`,
    value: values[name],
    onChange: (event: { target: { value: string } }) =>
      setEdits({ ...edits, [name]: event.target.value }),
    className: 'min-h-10 w-full rounded-md border border-soft/60 bg-white px-2 figures',
  })

  return (
    <form
      className="grid gap-3"
      onSubmit={(event) => {
        event.preventDefault()
        if (hasChanges && amount !== null) save.mutate(patch)
      }}
    >
      <h3 className="font-semibold">Correct this loan</h3>
      <Labelled id={`${id}-currency`} label="Currency">
        <select {...field('currency')}>
          {CURRENCIES.map((currency) => (
            <option key={currency}>{currency}</option>
          ))}
        </select>
      </Labelled>
      <Labelled id={`${id}-outstanding_minor`} label="Outstanding">
        <input
          {...field('outstanding_minor')}
          inputMode="decimal"
          aria-invalid={amount === null}
          aria-describedby={amount === null ? `${id}-problem` : undefined}
        />
        {amount === null && (
          <span id={`${id}-problem`} className="text-stop">
            Write an amount like 1250.50 or -40.
          </span>
        )}
      </Labelled>
      <div className="grid grid-cols-2 gap-2">
        <Labelled id={`${id}-disbursed_on`} label="Disbursed">
          <input type="date" {...field('disbursed_on')} />
        </Labelled>
        <Labelled id={`${id}-matures_on`} label="Matures">
          <input type="date" {...field('matures_on')} />
        </Labelled>
      </div>
      {save.isError ? (
        <Alert>
          {save.error.message}
          {save.error instanceof ApiError &&
            save.error.problem.code === 'VERSION_CONFLICT' &&
            ' What you typed is still here. Compare it with the loan above, then save again or undo it.'}
        </Alert>
      ) : (
        seen !== row && (
          <output className="rounded-md bg-person-wash px-3 py-2 text-person">
            This loan changed while you were typing. The loan above is the newest.
          </output>
        )
      )}
      <div className="flex gap-2">
        <Button
          look="primary"
          type="submit"
          disabled={!hasChanges || amount === null || save.isPending}
        >
          Save correction
        </Button>
        {Object.keys(edits).length > 0 && (
          <Button
            onClick={() => {
              setEdits({})
              save.reset()
            }}
          >
            Undo typing
          </Button>
        )}
      </div>
      {seen.loan.merged_into && (
        <Button disabled={save.isPending} onClick={() => save.mutate({ status: 'active' })}>
          Reopen this merged loan
        </Button>
      )}
      <p className="text-soft">The agent leaves a loan alone once a person has corrected it.</p>
    </form>
  )
}

const Labelled = ({ id, label, children }: { id: string; label: string; children: ReactNode }) => (
  <div className="grid gap-1">
    <label htmlFor={id}>{label}</label>
    {children}
  </div>
)
