import history from '../../../contract/history.json'
import type { RoomEvent } from '@/api/types.ts'
import { describe as describeEvent, describeCall } from './describe.ts'

const [first] = history.events as RoomEvent[]
if (!first) throw new Error('The history is empty')
const step = (tool: string, args: Record<string, unknown>, result: string): RoomEvent => ({
  seq: 2,
  created_at: first.created_at,
  actor: null,
  agent_step_id: null,
  type: 'step_finished',
  step_id: 's',
  tool,
  arguments: args,
  result,
  changes: [],
})

test('the shared history in words', () => {
  const lines = (history.events as RoomEvent[]).map((event) => {
    const { who, title, details } = describeEvent(event)
    return [`${who}: ${title}`, ...details].join(' | ')
  })
  expect(lines[0]).toBe('Asha: Started the run | 60 loans')
  expect(lines[4]).toContain('Status: active → merged into LN-0003')
  expect(lines[5]).toMatch(/^Kabir: Corrected LN-0001 \| Matures: .* → 01 Jan 2031$/)
  expect(lines[6]).toMatch(/^Asha: Rewound to step 2 \| \d loans? restored, kept LN-0001$/)
})

test('checks, refusals and calls that make no sense', () => {
  const found = describeEvent(step('find_suspects', { check: 'dates' }, '{"found":1}'))
  expect(found).toMatchObject({ title: 'Check dates', details: ['1 unusual row to look at'] })
  const refused = describeEvent(step('correct_field', { loan_id: 'LN-1' }, 'Refused: a person.'))
  expect(refused.details).toEqual(['Refused: a person.'])
  expect(describeCall('read_loan', { loan_id: 7 })).toBe('Read ?')
  expect(describeCall('drop_table', {})).toBe('Call drop_table')
})

test("an edit by a person's own AI tool says so, and why", () => {
  const edit = (history.events as RoomEvent[]).find((event) => event.type === 'corrected')
  if (!edit) throw new Error('The history has no correction')
  const { who, details } = describeEvent({ ...edit, through: 'mcp', reason: 'The note says so.' })
  expect(who).toBe(edit.actor?.name)
  expect(details.slice(-2)).toEqual(['Why: The note says so.', 'Through an AI tool (MCP)'])
})
