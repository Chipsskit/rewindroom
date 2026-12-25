import type { RoomEvent } from '@/api/types.ts'
import { formatTime } from '@/ui/format.ts'
import { describe, type Kind } from './describe.ts'

const DOT: Record<Kind, string> = {
  agent: 'bg-agent',
  person: 'bg-person',
  rewind: 'bg-rewind',
  run: 'bg-soft',
}
const NAME: Record<Kind, string> = {
  agent: 'text-agent',
  person: 'text-person',
  rewind: 'text-rewind',
  run: 'text-soft',
}

interface Props {
  events: readonly RoomEvent[]
  undone: ReadonlyMap<number, number>
  /** The step being looked at, or null for now. */
  selected: number | null
  onSelect: (seq: number | null) => void
}

/** The newest step is on top. Choosing one shows the ledger as it was right after it. */
export function Timeline({ events, undone, selected, onSelect }: Props) {
  const newest = events.at(-1)?.seq
  return (
    <ol reversed aria-label="Timeline" className="relative">
      {events.toReversed().map((event) => {
        const { kind, who, title, details } = describe(event)
        const undoneBy = undone.get(event.seq)
        const isSelected = selected === event.seq
        const isAfterSelected = selected !== null && event.seq > selected
        return (
          <li key={event.seq} data-kind={kind} data-undone={undoneBy !== undefined || undefined}>
            <button
              type="button"
              aria-pressed={isSelected}
              onClick={() => onSelect(isSelected || event.seq === newest ? null : event.seq)}
              className={`grid w-full grid-cols-[2.25rem_1rem_1fr] gap-x-2 px-3 text-left outline-offset-[-3px] ${
                isSelected ? 'bg-rewind-wash' : 'hover:bg-desk/70'
              }`}
            >
              <span className="py-2 text-right figures text-soft">{event.seq}</span>
              <span aria-hidden className="relative">
                <span
                  className={`absolute inset-y-0 left-1/2 -translate-x-1/2 border-l-2 ${
                    undoneBy !== undefined || isAfterSelected
                      ? 'border-dashed border-soft/50'
                      : 'border-soft/50'
                  }`}
                />
                <span
                  className={`absolute top-3 left-1/2 size-3 -translate-x-1/2 rounded-full ring-3 ring-sheet ${DOT[kind]}`}
                />
              </span>
              <span className="min-w-0 py-2 break-words">
                <span className={undoneBy === undefined ? '' : 'text-soft line-through'}>
                  <span className={`font-semibold ${NAME[kind]}`}>{who}</span> {title}
                </span>
                {undoneBy !== undefined && (
                  <span className="block text-rewind">Undone by step {undoneBy}</span>
                )}
                {details.map((detail) => (
                  <span key={detail} className="block text-soft">
                    {detail}
                  </span>
                ))}
                <time dateTime={event.created_at} className="sr-only">
                  {formatTime(event.created_at)}
                </time>
              </span>
            </button>
          </li>
        )
      })}
    </ol>
  )
}
