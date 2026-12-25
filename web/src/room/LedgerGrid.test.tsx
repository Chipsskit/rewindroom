import { render, screen } from '@testing-library/react'
import history from '../../../contract/history.json'
import type { LedgerRow } from '@/api/types.ts'
import { LedgerGrid } from './LedgerGrid.tsx'

const [sample] = history.start as LedgerRow[]
if (!sample) throw new Error('The history is empty')
const rows = Array.from({ length: 2_000 }, (_, index) => ({
  ...sample,
  loan: { ...sample.loan, loan_id: `LN-${String(index + 1).padStart(4, '0')}` },
}))

beforeEach(() => {
  // jsdom has no layout, so the panel needs a size.
  vi.spyOn(Element.prototype, 'clientHeight', 'get').mockReturnValue(600)
  vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(1_000)
})
afterEach(() => vi.restoreAllMocks())

test('2,000 loans, only a screenful of rows, and a table that knows its real length', () => {
  render(
    <LedgerGrid
      rows={rows}
      highlight={{ seq: 3, kind: 'agent', cells: new Map([['LN-0002', ['currency']]]) }}
      isFollowing={false}
      openLoanId={null}
      onOpen={() => {}}
    />,
  )
  const drawn = screen.getAllByRole('rowheader')
  expect(drawn.length).toBeGreaterThan(10)
  expect(drawn.length).toBeLessThan(40)
  expect(screen.getByRole('table')).toHaveAttribute('aria-rowcount', '2001')
  const changed = document.querySelectorAll('[data-changed]')
  expect(changed).toHaveLength(1)
  expect(changed[0]?.closest('tr')).toHaveAttribute('aria-rowindex', '3')
})
