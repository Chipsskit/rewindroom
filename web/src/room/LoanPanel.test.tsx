import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import history from '../../../contract/history.json'
import type { LedgerRow } from '@/api/types.ts'
import { LoanPanel } from './LoanPanel.tsx'

const row = history.start[0] as LedgerRow
const newer: LedgerRow = {
  ...row,
  version: 2,
  loan: { ...row.loan, outstanding_minor: 77_700, currency: 'EUR' },
}

function panel(shown: LedgerRow, readOnlyBecause: string | null = null) {
  return (
    <QueryClientProvider client={new QueryClient()}>
      <LoanPanel runId="r" row={shown} readOnlyBecause={readOnlyBecause} onClose={() => {}} />
    </QueryClientProvider>
  )
}

afterEach(() => vi.unstubAllGlobals())

test('a conflict keeps what was typed, and saving again builds on the newer version', async () => {
  const bodies: unknown[] = []
  vi.stubGlobal('fetch', async (request: Request) => {
    bodies.push(await request.json())
    if (bodies.length > 1) return Response.json({})
    const problem = {
      code: 'VERSION_CONFLICT',
      message: 'Kabir changed it first.',
      changed_by: 'Kabir',
      current: newer,
    }
    return Response.json(problem, { status: 409 })
  })
  render(panel(row))
  const user = userEvent.setup()
  const amount = screen.getByRole('textbox', { name: 'Outstanding' })
  await user.clear(amount)
  await user.type(amount, '1,250.5')
  await user.click(screen.getByRole('button', { name: 'Save correction' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Kabir changed it first.')
  expect(amount).toHaveValue('1,250.5')
  expect(screen.getByLabelText('Currency')).toHaveValue('EUR') // not touched, so it shows the newest

  await user.click(screen.getByRole('button', { name: 'Save correction' }))
  const patch = { outstanding_minor: 125_050 }
  expect(bodies).toEqual([
    { loan_id: row.loan.loan_id, expected_version: 1, patch },
    { loan_id: row.loan.loan_id, expected_version: 2, patch },
  ])
})

test('the form follows the live loan until something is typed', async () => {
  const { rerender } = render(panel(row))
  rerender(panel(newer))
  const amount = screen.getByRole('textbox', { name: 'Outstanding' })
  expect(amount).toHaveValue('777.00')
  await userEvent.setup().type(amount, '1')
  rerender(panel({ ...newer, version: 3 }))
  expect(amount).toHaveValue('777.001')
  expect(screen.getByRole('status')).toHaveTextContent('changed while you were typing')
  expect(screen.getByRole('button', { name: 'Save correction' })).toBeDisabled()
})

test('a reason replaces the form when the loan can only be read', () => {
  render(panel(row, 'Only an Operator can correct a loan.'))
  expect(screen.getByText('Only an Operator can correct a loan.')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Save correction' })).not.toBeInTheDocument()
})
