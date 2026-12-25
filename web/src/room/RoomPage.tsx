import { useMutation } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { api, ApiError, unwrap } from '@/api/client.ts'
import type { Resolution, Session, User } from '@/api/types.ts'
import { goToRun } from '@/app/address.ts'
import { signOut } from '@/session/session.ts'
import { Alert } from '@/ui/Alert.tsx'
import { Button } from '@/ui/Button.tsx'
import { plural } from '@/ui/format.ts'
import { ConflictDialog } from './ConflictDialog.tsx'
import type { Link } from './connection.ts'
import { describe, describeCall } from './describe.ts'
import { LedgerGrid, type Highlight } from './LedgerGrid.tsx'
import { LoanPanel } from './LoanPanel.tsx'
import { changedFields, changesOf, findUndone, rowsAt, type RoomState } from './state.ts'
import { Timeline } from './Timeline.tsx'
import { useRoom } from './useRoom.ts'

export function RoomPage({ runId, session }: { runId: string; session: Session }) {
  const { room, link, people } = useRoom(runId, session.token)

  if (room.isError)
    return (
      <main className="mx-auto grid max-w-xl justify-items-start gap-4 px-4 py-16">
        <h1 className="text-2xl font-semibold">This room cannot be opened</h1>
        <Alert>{room.error.message}</Alert>
        <div className="flex gap-2">
          <Button look="primary" onClick={() => void room.refetch()}>
            Try again
          </Button>
          <Button onClick={() => goToRun(null)}>Leave the room</Button>
        </div>
      </main>
    )
  if (!room.data) return <output className="block p-10 text-soft">Opening the room</output>
  return <Room state={room.data} link={link} people={people} user={session.user} />
}

interface RoomProps {
  state: RoomState
  link: Link
  people: User[]
  user: User
}

function Room({ state, link, people, user }: RoomProps) {
  const isOperator = user.role === 'operator'
  const [selected, setSelected] = useState<number | null>(null)
  const [openLoanId, setOpenLoanId] = useState<string | null>(null)
  const [isFollowing, setIsFollowing] = useState(true)
  const [search, setSearch] = useState('')
  const [onlyChanged, setOnlyChanged] = useState(false)
  const [tab, setTab] = useState<'timeline' | 'ledger'>('ledger')

  const undone = useMemo(() => findUndone(state.events), [state.events])
  const ledger = useMemo(
    () => (selected === null ? state.rows : rowsAt(state, selected)),
    [state, selected],
  )
  const rows = useMemo(() => {
    const words = search.trim().toLowerCase()
    return [...ledger.values()].filter(
      ({ loan, version }) =>
        (!onlyChanged || version > 1) &&
        (!words || `${loan.loan_id} ${loan.borrower} ${loan.branch}`.toLowerCase().includes(words)),
    )
  }, [ledger, search, onlyChanged])
  const highlight = useMemo(() => findHighlight(state, selected), [state, selected])
  const openRow = openLoanId === null ? undefined : ledger.get(openLoanId)
  const newest = state.events.at(-1)

  return (
    <main className="flex h-dvh flex-col overflow-hidden">
      <Deck state={state} link={link} people={people} user={user} />
      <p aria-live="polite" className="sr-only">
        {newest && `${describe(newest).who}: ${describe(newest).title}`}
      </p>
      <nav aria-label="View" className="flex gap-2 p-2 md:hidden">
        {(['ledger', 'timeline'] as const).map((name) => (
          <Button
            key={name}
            aria-pressed={tab === name}
            look={tab === name ? 'primary' : 'plain'}
            onClick={() => setTab(name)}
            className="flex-1"
          >
            {name === 'ledger' ? 'Ledger' : 'Timeline'}
          </Button>
        ))}
      </nav>
      <div className="flex min-h-0 flex-1 gap-3 p-3 max-md:pt-0">
        <section
          aria-label="What happened"
          className={`w-full shrink-0 overflow-auto rounded-md bg-sheet py-1 [overflow-anchor:none] md:w-72 xl:w-88 ${
            tab === 'timeline' ? '' : 'max-md:hidden'
          }`}
        >
          <Timeline
            events={state.events}
            undone={undone}
            selected={selected}
            onSelect={(seq) => {
              setSelected(seq)
              setTab('ledger')
            }}
          />
        </section>
        <section
          aria-label="Loans"
          className={`relative flex min-w-0 flex-1 flex-col overflow-hidden rounded-md bg-sheet ${
            tab === 'ledger' ? '' : 'max-md:hidden'
          }`}
        >
          {selected !== null && (
            <PreviewBar
              state={state}
              seq={selected}
              isOperator={isOperator}
              onLeave={() => setSelected(null)}
            />
          )}
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-rule p-3">
            <input
              type="search"
              aria-label="Find a loan, borrower or branch"
              placeholder="Loan, borrower or branch"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              className="min-h-10 min-w-0 flex-1 basis-48 rounded-md border border-soft/60 bg-white px-3 placeholder:text-soft"
            />
            <Toggle label="Only changed" isOn={onlyChanged} onChange={setOnlyChanged} />
            <Toggle label="Follow changes" isOn={isFollowing} onChange={setIsFollowing} />
            <output className="text-soft">{plural(rows.length, 'loan')}</output>
          </div>
          <div className="flex min-h-0 flex-1">
            <div className="min-w-0 flex-1">
              <LedgerGrid
                rows={rows}
                highlight={highlight}
                isFollowing={isFollowing}
                openLoanId={openLoanId}
                onOpen={setOpenLoanId}
              />
            </div>
            {openRow && (
              <LoanPanel
                key={openRow.loan.loan_id}
                runId={state.id}
                row={openRow}
                readOnlyBecause={
                  selected !== null
                    ? 'You are looking at an earlier step. Go back to now to correct a loan.'
                    : isOperator
                      ? null
                      : 'Only an Operator can correct a loan.'
                }
                onClose={() => setOpenLoanId(null)}
              />
            )}
          </div>
        </section>
      </div>
    </main>
  )
}

/** The cells changed by the chosen step, or by the newest step that changed anything. */
function findHighlight(state: RoomState, selected: number | null): Highlight | null {
  const event =
    selected === null
      ? state.events.findLast((candidate) => changesOf(candidate).length > 0)
      : state.events.find(({ seq }) => seq === selected)
  if (!event) return null
  return {
    seq: event.seq,
    kind: describe(event).kind,
    cells: new Map(
      changesOf(event).map((change) => [change.after.loan.loan_id, changedFields(change)]),
    ),
  }
}

const Toggle = ({
  label,
  isOn,
  onChange,
}: {
  label: string
  isOn: boolean
  onChange: (isOn: boolean) => void
}) => (
  <label className="flex min-h-10 items-center gap-2">
    <input
      type="checkbox"
      checked={isOn}
      onChange={(event) => onChange(event.target.checked)}
      className="size-4.5 accent-ink"
    />
    {label}
  </label>
)

// --- The deck: who, what state, and the controls ---------------------------------------------------

function Deck({ state, link, people, user }: RoomProps) {
  const [isCopied, setIsCopied] = useState(false)
  const params = { path: { run_id: state.id } }
  const pause = useMutation({
    mutationFn: () => unwrap(api.POST('/v1/runs/{run_id}/pause', { params })),
  })
  const resume = useMutation({
    mutationFn: () => unwrap(api.POST('/v1/runs/{run_id}/resume', { params })),
  })
  const error = pause.error ?? resume.error
  const isScripted = state.model.startsWith('stand-in')

  return (
    <header className="on-deck bg-deck text-white">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3 max-md:gap-y-1">
        <div>
          <h1 className="text-lg font-bold">
            <button type="button" onClick={() => goToRun(null)} className="hover:underline">
              RewindRoom
            </button>
          </h1>
          <p className="text-deck-soft">
            Live. {isScripted ? 'Scripted demo agent, no AI' : `Model: ${state.model}`}
          </p>
        </div>
        <RunStatus state={state} />
        {user.role === 'operator' && (
          <div className="flex gap-2">
            {state.status === 'running' ? (
              <Button
                look="deck"
                disabled={state.pauseRequested || pause.isPending}
                onClick={() => {
                  resume.reset()
                  pause.mutate()
                }}
              >
                Pause
              </Button>
            ) : (
              <Button
                look="deck"
                disabled={state.status === 'finished' || resume.isPending}
                onClick={() => {
                  pause.reset()
                  resume.mutate()
                }}
              >
                Resume
              </Button>
            )}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-x-4 md:ml-auto md:gap-y-2">
          {link !== 'live' && (
            <output className="font-semibold text-person-wash">
              {link === 'connecting' ? 'Connecting' : 'Connection lost. Reconnecting'}
            </output>
          )}
          <ul aria-label="In this room" className="flex flex-wrap gap-x-4">
            {people.map((person) => (
              <li key={person.id}>
                {person.name}
                {person.id === user.id && ' (you)'}
                <span className="text-deck-soft">
                  , {person.role === 'operator' ? 'Operator' : 'Viewer'}
                </span>
              </li>
            ))}
          </ul>
          <button
            type="button"
            className="min-h-10 underline underline-offset-4"
            onClick={() =>
              void navigator.clipboard
                .writeText(window.location.href)
                .then(() => setIsCopied(true))
                .catch(() => window.prompt('Copy this link', window.location.href))
            }
          >
            {isCopied ? 'Link copied' : 'Copy room link'}
          </button>
          <button type="button" onClick={signOut} className="min-h-10 underline underline-offset-4">
            Switch account
          </button>
        </div>
      </div>
      {error && (
        <div className="px-4 pb-3">
          <Alert>{error.message}</Alert>
        </div>
      )}
    </header>
  )
}

function RunStatus({ state }: { state: RoomState }) {
  const last = state.events.at(-1)
  const next = last?.type === 'paused' ? last.next_step : null
  const [label, detail] = state.pauseRequested
    ? ['Pausing', 'The current step finishes first']
    : state.status === 'running'
      ? ['Running', 'The agent is at work']
      : state.status === 'finished'
        ? ['Finished', 'Rewind to go on from an earlier step']
        : [
            'Paused',
            next ? `Next: ${describeCall(next.tool, next.arguments)}` : pausedBecause(last),
          ]
  return (
    <output aria-label="Run">
      <span className="text-lg font-semibold">{label}</span>
      <span className="block text-deck-soft">{detail}</span>
    </output>
  )
}

const pausedBecause = (last: RoomState['events'][number] | undefined) =>
  last?.type === 'paused' ? describe(last).title : 'Resume, or rewind to an earlier step'

// --- Looking at an earlier step --------------------------------------------------------------------

interface PreviewBarProps {
  state: RoomState
  seq: number
  isOperator: boolean
  onLeave: () => void
}

function PreviewBar({ state, seq, isOperator, onLeave }: PreviewBarProps) {
  const rewind = useMutation({
    mutationFn: (resolutions: Resolution[]) =>
      unwrap(
        api.POST('/v1/runs/{run_id}/rewinds', {
          params: { path: { run_id: state.id } },
          body: { to_seq: seq, head_seq: state.head, resolutions },
        }),
      ),
    onSuccess: onLeave,
  })
  const problem = rewind.error instanceof ApiError ? rewind.error.problem : null
  const conflicts = problem?.code === 'REWIND_CONFLICT' ? problem.conflicts : null

  return (
    <div className="grid gap-2 bg-rewind-wash p-3">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <p className="mr-auto">
          <span className="font-semibold">The ledger after step {seq}.</span>{' '}
          {isOperator && state.status === 'running' && 'Pause the run to rewind to it.'}
        </p>
        <Button onClick={onLeave}>Back to now</Button>
        {isOperator && (
          <Button
            look="rewind"
            disabled={state.status === 'running' || rewind.isPending}
            onClick={() => rewind.mutate([])}
          >
            Rewind to here
          </Button>
        )}
      </div>
      {conflicts ? (
        <ConflictDialog
          toSeq={seq}
          conflicts={conflicts}
          isPending={rewind.isPending}
          onDecide={(resolutions) => rewind.mutate(resolutions)}
          onCancel={() => rewind.reset()}
        />
      ) : (
        rewind.isError && <Alert>{rewind.error.message}</Alert>
      )}
    </div>
  )
}
