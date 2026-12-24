"""The ledger service. Every write to a ledger, by the agent or a person, happens here.

Each write is one transaction: lock the run, check the rules, change the rows, add one event.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from rewindroom.db import Conn, Pool
from rewindroom.models import (
    CorrectionRequest,
    Event,
    LedgerRow,
    Loan,
    LoanPatch,
    RewindRequest,
    Rewound,
    RowChange,
    RunView,
    StepFinished,
    User,
    event_adapter,
)
from rewindroom.problems import (
    FieldProblem,
    InvalidInput,
    NotFound,
    ProblemError,
    QuotaExhausted,
    RewindConflict,
    RowConflict,
    RunNotPaused,
    StaleView,
    VersionConflict,
)

KEEP_RUNS_FOR = timedelta(hours=24)
_EVENTS = "SELECT e.*, u.name AS actor_name FROM events e LEFT JOIN users u ON u.id = e.actor_id "


class PersonEditedError(Exception):
    """The agent tried to change a row that holds a person's edit."""


@dataclass(frozen=True)
class Merge:
    """Closes a duplicate loan and links it to the one that stays."""

    into: str

    def apply(self, loan: Loan) -> Loan:
        return loan.model_copy(update={"status": "merged", "merged_into": self.into})


@dataclass(frozen=True)
class AgentWrite:
    loan_id: str
    expected_version: int
    patch: LoanPatch | Merge


class Ledger:
    def __init__(self, pool: Pool, runs_per_day: int = 100) -> None:
        self._pool = pool
        self._runs_per_day = runs_per_day

    # --- Reading -------------------------------------------------------------------------------

    async def get_run(self, run_id: UUID) -> RunView:
        async with self._pool.connection() as conn:
            # One snapshot for both reads, so the rows always belong to `head_seq`.
            await conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            run = await (await conn.execute("SELECT * FROM runs WHERE id = %s", (run_id,))).fetchone()
            if run is None:
                raise _no_run()
            rows = await (
                await conn.execute(
                    "SELECT loan, version, person_seq FROM ledger_rows WHERE run_id = %s ORDER BY loan_id", (run_id,)
                )
            ).fetchall()
        return RunView(**run, rows=[LedgerRow(**row) for row in rows])

    async def get_events(self, run_id: UUID, after: int = 0) -> list[Event]:
        async with self._pool.connection() as conn:
            if not await (await conn.execute("SELECT 1 FROM runs WHERE id = %s", (run_id,))).fetchone():
                raise _no_run()
            return await _events_after(conn, run_id, after)

    # --- Writing -------------------------------------------------------------------------------

    async def create_run(self, user: User, loans: Sequence[Loan]) -> UUID:
        async with self._pool.connection() as conn:
            # Two people may start at the same moment. Counting has to wait for the other one's insert.
            await conn.execute("SELECT pg_advisory_xact_lock(hashtext('create_run'))")
            await conn.execute("DELETE FROM runs WHERE created_at < now() - %s", (KEEP_RUNS_FOR,))
            count = await (await conn.execute("SELECT count(*) AS n FROM runs")).fetchone()
            if count and count["n"] >= self._runs_per_day:
                raise ProblemError(QuotaExhausted(message="All live runs for today are used. Try again tomorrow."))
            # Paused, because no agent is attached yet. Milestone 2 starts it.
            run = await (
                await conn.execute(
                    "INSERT INTO runs (created_by, status) VALUES (%s, 'paused') RETURNING *", (user.id,)
                )
            ).fetchone()
            assert run is not None
            async with conn.cursor().copy("COPY ledger_rows (run_id, loan_id, loan) FROM STDIN") as copy:
                for loan in loans:
                    await copy.write_row((run["id"], loan.loan_id, Jsonb(loan.model_dump(mode="json"))))
            await _append(conn, run, "run_started", {"loans": len(loans)}, actor_id=user.id)
        run_id: UUID = run["id"]
        return run_id

    async def correct(self, run_id: UUID, user: User, request: CorrectionRequest) -> Event:
        """A person changes one loan. Allowed at any time, also while the agent works."""
        async with self._pool.connection() as conn:
            run = await _lock(conn, run_id)
            row = await _row(conn, run_id, request.loan_id)
            await _check_version(conn, run_id, row, request.expected_version)
            loan = request.patch.apply(row.loan)
            if loan == row.loan:
                raise ProblemError(InvalidInput(message="The loan already has these values."))
            seq = run["head_seq"] + 1
            change = await _write(conn, run_id, row, loan, person_seq=seq)
            return await _append(conn, run, "corrected", {"changes": [change]}, actor_id=user.id)

    async def record_step(
        self,
        run_id: UUID,
        step_id: UUID,
        *,
        tool: str,
        arguments: dict[str, Any],
        result: str,
        writes: Sequence[AgentWrite] = (),
    ) -> StepFinished:
        """The agent finished one tool call. Calling it again with the same `step_id` changes nothing."""
        async with self._pool.connection() as conn:
            run = await _lock(conn, run_id)
            # This check comes first: a repeated step must succeed even if the run was paused since.
            if done := await _find_step(conn, run_id, step_id):
                return done
            if run["status"] != "running":
                raise ProblemError(RunNotPaused(message="The run is not running.", status=run["status"]))
            changes = []
            for write in writes:
                row = await _row(conn, run_id, write.loan_id)
                if row.person_seq is not None:
                    raise PersonEditedError(write.loan_id)
                await _check_version(conn, run_id, row, write.expected_version)
                changes.append(await _write(conn, run_id, row, write.patch.apply(row.loan), person_seq=None))
            payload = {"tool": tool, "arguments": arguments, "result": result, "changes": changes}
            event = await _append(conn, run, "step_finished", payload, step_id=step_id, agent_step_id=step_id)
        assert isinstance(event, StepFinished)
        return event

    async def rewind(self, run_id: UUID, user: User, request: RewindRequest) -> Rewound:
        """Puts the ledger back to the moment after event `to_seq`, as one new event."""
        async with self._pool.connection() as conn:
            run = await _lock(conn, run_id)
            if run["status"] == "running":
                raise ProblemError(RunNotPaused(status=run["status"]))
            if request.head_seq != run["head_seq"]:
                raise ProblemError(StaleView(head_seq=run["head_seq"]))
            if request.to_seq >= run["head_seq"]:
                raise _invalid("to_seq", "Choose an event before the newest one.")

            later = await _events_after(conn, run_id, request.to_seq)
            targets = _rows_before(later)
            current = await _rows(conn, run_id, list(targets))
            different = {loan_id: row for loan_id, row in targets.items() if current[loan_id].loan != row.loan}
            conflicts = _find_conflicts(different, current, later, request.to_seq)
            choices = {choice.loan_id: choice.action for choice in request.resolutions}
            if unknown := choices.keys() - conflicts.keys():
                raise _invalid("resolutions", f"No conflict on {', '.join(sorted(unknown))}.")
            if conflicts.keys() - choices.keys():
                raise ProblemError(RewindConflict(conflicts=list(conflicts.values())))

            kept = sorted(loan_id for loan_id, action in choices.items() if action == "keep")
            changes = [
                await _write(conn, run_id, current[loan_id], target.loan, person_seq=target.person_seq)
                for loan_id, target in sorted(different.items())
                if loan_id not in kept
            ]
            # The agent's memory has to follow the ledger, so the run points at the step of that moment.
            moment = await (
                await conn.execute(
                    "SELECT agent_step_id FROM events WHERE run_id = %s AND seq = %s", (run_id, request.to_seq)
                )
            ).fetchone()
            assert moment is not None
            payload = {"to_seq": request.to_seq, "changes": changes, "kept": kept}
            event = await _append(
                conn, run, "rewound", payload, actor_id=user.id, agent_step_id=moment["agent_step_id"]
            )
            # A finished run has work to do again.
            await conn.execute("UPDATE runs SET status = 'paused' WHERE id = %s", (run_id,))
        assert isinstance(event, Rewound)
        return event


def ledger_hash(rows: Sequence[LedgerRow]) -> str:
    """Equal ledgers have equal hashes. Versions are left out, because a rewind raises them."""
    loans = sorted((row.loan.model_dump(mode="json") for row in rows), key=lambda loan: loan["loan_id"])
    return hashlib.sha256(json.dumps(loans, sort_keys=True).encode()).hexdigest()


# --- Rewind rules, without a database ------------------------------------------------------------


def _rows_before(later: Sequence[Event]) -> dict[str, LedgerRow]:
    """For each loan changed in these events, the row as it was before the first change."""
    rows: dict[str, LedgerRow] = {}
    for event in later:
        if event.type != "run_started":
            for change in event.changes:
                rows.setdefault(change.before.loan.loan_id, change.before)
    return rows


def _find_conflicts(
    targets: dict[str, LedgerRow], current: dict[str, LedgerRow], later: Sequence[Event], to_seq: int
) -> dict[str, RowConflict]:
    """Rows that hold a person's edit made after the target. An edit that was already undone is no conflict."""
    by_seq = {event.seq: event for event in later}
    conflicts = {}
    for loan_id, target in sorted(targets.items()):
        row = current[loan_id]
        if row.person_seq is not None and row.person_seq > to_seq:
            edit = by_seq[row.person_seq]
            assert edit.actor is not None
            conflicts[loan_id] = RowConflict(
                loan_id=loan_id, edited_by=edit.actor.name, edited_at=edit.created_at, current=row, target=target
            )
    return conflicts


# --- SQL -----------------------------------------------------------------------------------------


async def _lock(conn: Conn, run_id: UUID) -> dict[str, Any]:
    """Writers of one run wait for each other here. Other runs are not affected."""
    run = await (await conn.execute("SELECT * FROM runs WHERE id = %s FOR UPDATE", (run_id,))).fetchone()
    if run is None:
        raise _no_run()
    return run


async def _rows(conn: Conn, run_id: UUID, loan_ids: list[str]) -> dict[str, LedgerRow]:
    rows = await (
        await conn.execute(
            "SELECT loan, version, person_seq FROM ledger_rows WHERE run_id = %s AND loan_id = ANY(%s)",
            (run_id, loan_ids),
        )
    ).fetchall()
    return {row["loan"]["loan_id"]: LedgerRow(**row) for row in rows}


async def _row(conn: Conn, run_id: UUID, loan_id: str) -> LedgerRow:
    rows = await _rows(conn, run_id, [loan_id])
    if loan_id not in rows:
        raise ProblemError(NotFound(message=f"There is no loan {loan_id}."))
    return rows[loan_id]


async def _check_version(conn: Conn, run_id: UUID, row: LedgerRow, expected: int) -> None:
    if row.version == expected:
        return
    loan_id = row.loan.loan_id
    last = await (
        await conn.execute(
            "SELECT u.name FROM events e LEFT JOIN users u ON u.id = e.actor_id "
            "WHERE e.run_id = %s AND e.payload @> %s ORDER BY e.seq DESC LIMIT 1",
            (run_id, Jsonb({"changes": [{"after": {"loan": {"loan_id": loan_id}}}]})),
        )
    ).fetchone()
    changed_by = (last and last["name"]) or "The agent"
    raise ProblemError(
        VersionConflict(message=f"{changed_by} changed {loan_id} first.", changed_by=changed_by, current=row)
    )


async def _write(conn: Conn, run_id: UUID, row: LedgerRow, loan: Loan, *, person_seq: int | None) -> RowChange:
    after = LedgerRow(loan=loan, version=row.version + 1, person_seq=person_seq)
    await conn.execute(
        "UPDATE ledger_rows SET loan = %s, version = %s, person_seq = %s WHERE run_id = %s AND loan_id = %s",
        (Jsonb(loan.model_dump(mode="json")), after.version, person_seq, run_id, loan.loan_id),
    )
    return RowChange(before=row, after=after)


async def _append(
    conn: Conn,
    run: dict[str, Any],
    kind: str,
    payload: dict[str, Any],
    *,
    actor_id: UUID | None = None,
    step_id: UUID | None = None,
    agent_step_id: UUID | None = None,
) -> Event:
    """Adds the next event. Only call it while holding the lock of `_lock`."""
    if kind == "corrected":  # a person's edit does not change what the agent remembers
        agent_step_id = run["agent_step_id"]
    if "changes" in payload:
        payload = payload | {"changes": [change.model_dump(mode="json") for change in payload["changes"]]}
    seq = run["head_seq"] + 1
    await conn.execute(
        "INSERT INTO events (run_id, seq, type, actor_id, step_id, agent_step_id, payload) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (run["id"], seq, kind, actor_id, step_id, agent_step_id, Jsonb(payload)),
    )
    await conn.execute(
        "UPDATE runs SET head_seq = %s, agent_step_id = %s WHERE id = %s", (seq, agent_step_id, run["id"])
    )
    [event] = await _events_after(conn, run["id"], seq - 1)
    return event


async def _events_after(conn: Conn, run_id: UUID, after: int) -> list[Event]:
    cursor = await conn.execute(_EVENTS + "WHERE e.run_id = %s AND e.seq > %s ORDER BY e.seq", (run_id, after))
    return [_to_event(row) for row in await cursor.fetchall()]


async def _find_step(conn: Conn, run_id: UUID, step_id: UUID) -> StepFinished | None:
    cursor = await conn.execute(_EVENTS + "WHERE e.run_id = %s AND e.step_id = %s", (run_id, step_id))
    row = await cursor.fetchone()
    if row is None:
        return None
    event = _to_event(row)
    assert isinstance(event, StepFinished)
    return event


def _to_event(row: dict[str, Any]) -> Event:
    actor = {"id": row["actor_id"], "name": row["actor_name"]} if row["actor_id"] else None
    return event_adapter.validate_python({**row, **row["payload"], "actor": actor})


def _no_run() -> ProblemError:
    return ProblemError(NotFound(message="There is no such run. Runs are deleted after a day."))


def _invalid(field: str, message: str) -> ProblemError:
    return ProblemError(InvalidInput(message=message, fields=[FieldProblem(path=field, message=message)]))
