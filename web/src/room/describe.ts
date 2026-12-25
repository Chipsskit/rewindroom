import type { Loan, RoomEvent, RowChange } from '@/api/types.ts'
import { formatAmount, formatDate, plural } from '@/ui/format.ts'
import { changedFields, type LoanField } from './state.ts'

/** Who did it decides the colour, everywhere on the screen. */
export type Kind = 'agent' | 'person' | 'rewind' | 'run'

export interface Description {
  kind: Kind
  who: string
  title: string
  details: string[]
}

export const FIELD_LABELS: Partial<Record<LoanField, string>> = {
  currency: 'Currency',
  outstanding_minor: 'Outstanding',
  disbursed_on: 'Disbursed',
  matures_on: 'Matures',
  status: 'Status',
}

export function formatField(loan: Loan, field: LoanField): string {
  switch (field) {
    case 'outstanding_minor':
      return formatAmount(loan.outstanding_minor, loan.currency)
    case 'disbursed_on':
    case 'matures_on':
      return formatDate(loan[field])
    case 'status':
      return loan.merged_into ? `merged into ${loan.merged_into}` : loan.status
    default:
      return String(loan[field] ?? '')
  }
}

export function describeChange(change: RowChange): string[] {
  return changedFields(change)
    .filter((field) => field in FIELD_LABELS)
    .map(
      (field) =>
        `${FIELD_LABELS[field]}: ${formatField(change.before.loan, field)} → ${formatField(change.after.loan, field)}`,
    )
}

const CHECKS: Record<string, string> = {
  currency: 'currencies',
  negative_balance: 'negative balances',
  dates: 'dates',
  duplicates: 'duplicates',
}

const PAUSE_REASONS = {
  requested: 'Paused between two steps',
  server_restarted: 'The server restarted. Resume to go on',
  model_unavailable: 'The AI model did not answer. Resume to try again',
  quota_exhausted: "The AI model's free requests for today are used up",
  internal_error: 'Something went wrong on the server. Resume to try again',
} as const

/** A tool call in a few words. `arguments` come from the model, so nothing about them is certain. */
export function describeCall(tool: string, args: Record<string, unknown>): string {
  const text = (key: string) => (typeof args[key] === 'string' ? args[key] : '?')
  switch (tool) {
    case 'find_suspects':
      return `Check ${CHECKS[text('check')] ?? text('check')}`
    case 'read_loan':
      return `Read ${text('loan_id')}`
    case 'correct_field':
      return `Correct ${text('loan_id')}`
    case 'merge_duplicate':
      return `Merge ${text('duplicate_id')} into ${text('keep_id')}`
    default:
      return `Call ${tool}`
  }
}

export function describe(event: RoomEvent): Description {
  const who = event.actor?.name ?? 'Agent'
  switch (event.type) {
    case 'run_started':
      return {
        kind: 'run',
        who,
        title: 'Started the run',
        details: [plural(event.loans, 'loan')],
      }
    case 'step_finished':
      return {
        kind: 'agent',
        who,
        title: describeCall(event.tool, event.arguments),
        details: stepDetails(event),
      }
    case 'corrected':
      return {
        kind: 'person',
        who,
        title: `Corrected ${event.changes.map(({ after }) => after.loan.loan_id).join(', ')}`,
        details: [
          ...event.changes.flatMap(describeChange),
          ...(event.reason ? [`Why: ${event.reason}`] : []),
          ...(event.through ? ['Through an AI tool (MCP)'] : []),
        ],
      }
    case 'rewound':
      return {
        kind: 'rewind',
        who,
        title: `Rewound to step ${event.to_seq}`,
        details: [
          `${plural(event.changes.length, 'loan')} restored` +
            (event.kept.length > 0 ? `, kept ${event.kept.join(', ')}` : ''),
        ],
      }
    case 'pause_requested':
      return { kind: 'run', who, title: 'Pressed Pause', details: [] }
    case 'paused':
      return {
        kind: 'run',
        who: 'Run',
        title: PAUSE_REASONS[event.reason],
        details: event.next_step
          ? [`Next: ${describeCall(event.next_step.tool, event.next_step.arguments)}`]
          : [],
      }
    case 'resumed':
      return { kind: 'run', who, title: 'Resumed the run', details: [] }
    case 'run_finished':
      return {
        kind: 'run',
        who: 'Agent',
        title: event.reason === 'done' ? 'Finished' : 'Stopped at the step limit',
        details: [event.summary],
      }
  }
}

function stepDetails(event: Extract<RoomEvent, { type: 'step_finished' }>): string[] {
  if (event.changes.length > 0) {
    const reason = event.arguments['reason']
    return [
      ...event.changes.flatMap(describeChange),
      ...(typeof reason === 'string' ? [`Why: ${reason}`] : []),
    ]
  }
  if (event.tool === 'read_loan' && event.result.startsWith('{')) return []
  if (event.tool === 'find_suspects' && event.result.startsWith('{')) {
    const { found } = JSON.parse(event.result) as { found: number }
    return [found === 0 ? 'Nothing unusual' : `${plural(found, 'unusual row')} to look at`]
  }
  return [event.result] // a refusal, or a call that made no sense
}
