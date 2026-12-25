import { useVirtualizer } from '@tanstack/react-virtual'
import { memo, useEffect, useRef } from 'react'
import type { LedgerRow, Loan } from '@/api/types.ts'
import { formatAmount, formatDate } from '@/ui/format.ts'
import type { Kind } from './describe.ts'
import type { LoanField } from './state.ts'

const ROW_HEIGHT = 40
const HEADER_HEIGHT = 40

export interface Highlight {
  seq: number
  kind: Kind
  cells: ReadonlyMap<string, readonly LoanField[]>
}

interface Column {
  field: LoanField
  label: string
  width: string
  isNumber?: boolean
  show: (loan: Loan) => string
}

/** The columns that can change come first, so a change is on the screen without scrolling sideways. */
const COLUMNS: Column[] = [
  {
    field: 'borrower',
    label: 'Borrower',
    width: 'w-38 max-md:hidden',
    show: (loan) => loan.borrower,
  },
  { field: 'currency', label: 'Currency', width: 'w-22', show: (loan) => loan.currency },
  {
    field: 'outstanding_minor',
    label: 'Outstanding',
    width: 'w-40',
    isNumber: true,
    show: (loan) => formatAmount(loan.outstanding_minor, loan.currency),
  },
  {
    field: 'disbursed_on',
    label: 'Disbursed',
    width: 'w-31',
    show: (loan) => formatDate(loan.disbursed_on),
  },
  {
    field: 'matures_on',
    label: 'Matures',
    width: 'w-31',
    show: (loan) => formatDate(loan.matures_on),
  },
  {
    field: 'status',
    label: 'Status',
    width: 'w-44',
    show: (loan) => (loan.merged_into ? `Merged into ${loan.merged_into}` : 'Active'),
  },
  {
    field: 'principal_minor',
    label: 'Principal',
    width: 'w-40',
    isNumber: true,
    show: (loan) => formatAmount(loan.principal_minor, loan.currency),
  },
  { field: 'branch', label: 'Branch', width: 'w-30', show: (loan) => loan.branch },
]

const WASH: Record<Kind, string> = {
  agent: 'bg-agent-wash text-agent',
  person: 'bg-person-wash text-person',
  rewind: 'bg-rewind-wash text-rewind',
  run: '',
}

interface Props {
  rows: readonly LedgerRow[]
  highlight: Highlight | null
  /** Scrolls to the newest change. People can switch it off to look around in peace. */
  isFollowing: boolean
  openLoanId: string | null
  onOpen: (loanId: string) => void
}

/**
 * Draws only the rows near the screen, as in SpendWise. It is still a real <table>: two empty rows stand in
 * for everything not drawn, so the scrollbar is right and screen readers keep their table navigation.
 */
export function LedgerGrid({ rows, highlight, isFollowing, openLoanId, onOpen }: Props) {
  const panelRef = useRef<HTMLElement>(null)
  // The React Compiler is not used here, so its warning about this library does not apply.
  // oxlint-disable-next-line react/incompatible-library
  const virtualizer = useVirtualizer({
    count: rows.length,
    getScrollElement: () => panelRef.current,
    estimateSize: () => ROW_HEIGHT,
    overscan: 10,
    scrollPaddingStart: HEADER_HEIGHT,
  })

  const seq = highlight?.seq
  useEffect(() => {
    if (!isFollowing || seq === undefined) return
    const index = rows.findIndex((row) => highlight?.cells.has(row.loan.loan_id))
    if (index >= 0) virtualizer.scrollToIndex(index, { align: 'center' })
    // Only a new change moves the table. New rows for another reason must not.
    // oxlint-disable-next-line react/exhaustive-deps
  }, [seq, isFollowing])

  const drawn = virtualizer.getVirtualItems()
  const spaceAbove = drawn[0]?.start ?? 0
  const spaceBelow = virtualizer.getTotalSize() - (drawn.at(-1)?.end ?? 0)

  return (
    <section
      ref={panelRef}
      // Reachable by keyboard, because it scrolls in both directions.
      // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
      aria-label="Ledger"
      className="h-full overflow-auto bg-sheet"
    >
      <table className="w-full min-w-[75rem] table-fixed" aria-rowcount={rows.length + 1}>
        <thead className="sticky top-0 z-10 bg-sheet shadow-[0_1px_var(--color-soft)]">
          <tr style={{ height: HEADER_HEIGHT }}>
            <th scope="col" className="w-30 px-3 text-left font-semibold">
              Loan
            </th>
            {COLUMNS.map(({ field, label, width, isNumber }) => (
              <th
                key={field}
                scope="col"
                className={`px-3 font-semibold ${width} ${isNumber ? 'text-right' : 'text-left'}`}
              >
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <Spacer height={spaceAbove} />
          {drawn.map(({ index }) => {
            const row = rows[index]
            return (
              row && (
                <Row
                  key={row.loan.loan_id}
                  row={row}
                  rowIndex={index + 2}
                  changed={highlight?.cells.get(row.loan.loan_id)}
                  kind={highlight?.kind ?? 'run'}
                  seq={seq}
                  isOpen={row.loan.loan_id === openLoanId}
                  onOpen={onOpen}
                />
              )
            )
          })}
          <Spacer height={spaceBelow} />
        </tbody>
      </table>
      {rows.length === 0 && <p className="p-6 text-soft">No loan matches this filter.</p>}
    </section>
  )
}

/** Nothing to read here, so screen readers skip it. */
const Spacer = ({ height }: { height: number }) =>
  height > 0 && (
    <tr aria-hidden>
      {/* oxlint-disable-next-line jsx-a11y/control-has-associated-label */}
      <td colSpan={COLUMNS.length + 1} style={{ height, padding: 0 }} />
    </tr>
  )

interface RowProps {
  row: LedgerRow
  rowIndex: number
  changed: readonly LoanField[] | undefined
  kind: Kind
  seq: number | undefined
  isOpen: boolean
  onOpen: (loanId: string) => void
}

/** `memo` matters: scrolling draws the table many times a second, but its rows do not change. */
const Row = memo(function Row({ row, rowIndex, changed, kind, seq, isOpen, onOpen }: RowProps) {
  const { loan } = row
  return (
    <tr
      aria-rowindex={rowIndex}
      style={{ height: ROW_HEIGHT }}
      className={`relative border-b border-rule ${isOpen ? 'bg-desk' : 'hover:bg-desk/60'} ${
        loan.status === 'merged' ? 'text-soft' : ''
      }`}
    >
      <th scope="row" className="px-3 text-left font-normal whitespace-nowrap">
        {/* The button's ::after covers the row, so the whole row is clickable. */}
        <button
          type="button"
          aria-expanded={isOpen}
          onClick={() => onOpen(loan.loan_id)}
          className="figures underline-offset-4 after:absolute after:inset-0 hover:underline"
        >
          {loan.loan_id}
        </button>
        {row.person_seq !== null && (
          <span
            className="ml-2 inline-block size-2.5 rounded-full bg-person"
            title="Edited by a person"
          >
            <span className="sr-only">edited by a person</span>
          </span>
        )}
      </th>
      {COLUMNS.map(({ field, width, isNumber, show }) => {
        const isChanged = changed?.includes(field) ?? false
        return (
          <td
            // A new key restarts the animation when the same cell changes again.
            key={isChanged ? `${field}-${seq}` : field}
            data-changed={isChanged || undefined}
            className={`truncate px-3 ${width} ${isNumber ? 'text-right figures text-[0.9375rem]' : ''} ${
              isChanged ? `landing font-semibold ${WASH[kind]}` : ''
            }`}
          >
            {show(loan)}
          </td>
        )
      })}
    </tr>
  )
})
