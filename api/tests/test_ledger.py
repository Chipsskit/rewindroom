"""The promises of docs/architecture.md, checked against a real Postgres."""

import asyncio
import json
import random
from uuid import uuid4

import psycopg
import pytest

from rewindroom.agent.tools import use_tool
from rewindroom.db import Pool
from rewindroom.ledger import MergeTargetClosedError, PersonEditedError, ledger_hash
from rewindroom.models import CorrectionRequest, LedgerRow, LoanPatch, RewindRequest, RunView, changes_of
from rewindroom.problems import (
    InvalidInput,
    ProblemError,
    RewindConflict,
    RunNotPaused,
    RunNotRunning,
    StaleView,
    VersionConflict,
)
from tests.room import SMALL, Room

A, B, C = "LN-0001", "LN-0002", "LN-0003"


async def refused(problem: type, action: object) -> object:
    with pytest.raises(ProblemError) as caught:
        await action  # type: ignore[misc]
    assert isinstance(caught.value.problem, problem)
    return caught.value.problem


# --- Events --------------------------------------------------------------------------------------


async def test_the_ledger_can_be_rebuilt_from_the_seed_and_the_events(room: Room) -> None:
    await room.agent(A, outstanding_minor=1)
    await room.person(B, currency="EUR")
    await room.agent(C, merge_into=A)
    await room.rewind(2, LN_0002="restore")
    await room.person(A, outstanding_minor=2)

    rebuilt = {loan.loan_id: LedgerRow(loan=loan, version=1, person_seq=None) for loan in SMALL.loans}
    for event in await room.ledger.get_events(room.run_id):
        for change in changes_of(event):
            assert rebuilt[change.after.loan.loan_id] == change.before
            rebuilt[change.after.loan.loan_id] = change.after
    assert rebuilt == await room.rows()


async def test_simultaneous_writers_leave_no_gap_and_lose_nothing(room: Room) -> None:
    await asyncio.gather(*(room.person(loan.loan_id, outstanding_minor=5) for loan in SMALL.loans[:20]))
    events = await room.ledger.get_events(room.run_id)
    assert [event.seq for event in events] == list(range(1, 22))
    rows = await room.rows()
    assert all(rows[loan.loan_id].loan.outstanding_minor == 5 for loan in SMALL.loans[:20])


async def test_events_after_a_number(room: Room) -> None:
    for amount in (1, 2, 3):
        await room.person(A, outstanding_minor=amount)
    assert [event.seq for event in await room.ledger.get_events(room.run_id, after=2)] == [3, 4]


# --- Corrections ---------------------------------------------------------------------------------


async def test_of_two_people_who_edit_the_same_version_one_wins(room: Room) -> None:
    def edit(user: object, amount: int) -> object:
        request = CorrectionRequest(loan_id=A, expected_version=1, patch=LoanPatch(outstanding_minor=amount))
        return room.ledger.correct(room.run_id, user, request)  # type: ignore[arg-type]

    results = await asyncio.gather(edit(room.asha, 1), edit(room.kabir, 2), return_exceptions=True)  # type: ignore[call-overload]
    [error] = [result for result in results if isinstance(result, BaseException)]
    [winner] = [result for result in results if not isinstance(result, BaseException)]
    assert isinstance(error, ProblemError)
    assert isinstance(error.problem, VersionConflict)
    assert error.problem.changed_by == winner.actor.name
    assert error.problem.current == (await room.rows())[A]


async def test_a_conflict_names_the_agent_when_it_was_first(room: Room) -> None:
    await room.agent(A, outstanding_minor=1)
    request = CorrectionRequest(loan_id=A, expected_version=1, patch=LoanPatch(outstanding_minor=2))
    problem = await refused(VersionConflict, room.ledger.correct(room.run_id, room.asha, request))
    assert problem.changed_by == "The agent"  # type: ignore[attr-defined]


async def test_a_correction_that_changes_nothing_is_refused(room: Room) -> None:
    same = SMALL.loans[0].outstanding_minor
    await refused(InvalidInput, room.person(A, outstanding_minor=same))
    assert await room.head() == 1


async def test_a_person_can_reopen_a_merged_loan(room: Room) -> None:
    await room.agent(B, merge_into=A)
    assert (await room.rows())[B].loan.merged_into == A
    await room.person(B, status="active")
    loan = (await room.rows())[B].loan
    assert (loan.status, loan.merged_into) == ("active", None)


# --- The agent -----------------------------------------------------------------------------------


async def test_a_step_that_runs_again_is_recorded_once(room: Room) -> None:
    step_id = uuid4()
    first = await room.agent(A, outstanding_minor=1, step_id=step_id)
    await room.set_status("paused")
    again = await room.ledger.record_step(room.run_id, step_id, tool="correct_field", arguments={}, result="Done.")
    assert again == first
    assert await room.head() == 2


async def test_the_agent_cannot_change_a_row_that_a_person_edited(room: Room) -> None:
    await room.person(A, outstanding_minor=1)
    with pytest.raises(PersonEditedError):
        await room.agent(A, outstanding_minor=2)
    assert (await room.rows())[A].loan.outstanding_minor == 1
    assert await room.head() == 2


async def test_the_agent_cannot_write_while_the_run_is_paused(room: Room) -> None:
    step = room.ledger.record_step(room.run_id, uuid4(), tool="read_loan", arguments={}, result="")
    await refused(RunNotRunning, step)


# --- Rewind --------------------------------------------------------------------------------------


async def test_a_rewind_restores_the_exact_ledger_and_adds_one_event(room: Room) -> None:
    await room.agent(A, outstanding_minor=1)
    step = await room.agent(B, outstanding_minor=2)
    await room.agent(A, currency="EUR")
    await room.agent(C, merge_into=A)
    event = await room.rewind(3)

    assert await room.hash() == room.hashes[3]
    assert event.seq == 6
    assert event.actor is not None
    assert event.actor.name == "Asha"
    assert event.agent_step_id == step.step_id  # the agent's memory belongs to this step again
    assert len(await room.ledger.get_events(room.run_id)) == 6  # nothing was deleted


async def test_versions_never_go_back(room: Room) -> None:
    await room.agent(A, outstanding_minor=1)
    await room.rewind(1)
    row = (await room.rows())[A]
    assert row.loan == SMALL.loans[0]
    assert row.version == 3


async def test_a_rewind_can_be_rewound(room: Room) -> None:
    await room.agent(A, outstanding_minor=1)
    step = await room.agent(B, outstanding_minor=2)
    await room.rewind(1)
    event = await room.rewind(3)
    assert await room.hash() == room.hashes[3]
    assert event.agent_step_id == step.step_id


async def test_a_persons_later_edit_is_never_lost_silently(room: Room) -> None:
    await room.agent(A, outstanding_minor=1)
    edit = await room.person(A, room.kabir, outstanding_minor=2)
    before = await room.hash()

    problem = await refused(RewindConflict, room.rewind(1))
    [conflict] = problem.conflicts  # type: ignore[attr-defined]
    assert (conflict.loan_id, conflict.edited_by, conflict.edited_at) == (A, "Kabir", edit.created_at)
    assert conflict.current.loan.outstanding_minor == 2
    assert conflict.target.loan == SMALL.loans[0]
    assert await room.hash() == before
    assert await room.head() == 3


async def test_keep_leaves_only_the_named_row(room: Room) -> None:
    await room.agent(A, outstanding_minor=1)
    await room.person(A, outstanding_minor=2)
    await room.agent(B, outstanding_minor=3)
    event = await room.rewind(1, LN_0001="keep")
    rows = await room.rows()
    assert event.kept == [A]
    assert rows[A].loan.outstanding_minor == 2
    assert ledger_hash([row for row in rows.values() if row.loan.loan_id != A]) == ledger_hash(
        [LedgerRow(loan=loan, version=1, person_seq=None) for loan in SMALL.loans if loan.loan_id != A]
    )
    # It is still that person's edit, so the next rewind has to ask again.
    await refused(RewindConflict, room.rewind(1))


async def test_restore_gives_the_exact_ledger(room: Room) -> None:
    await room.person(A, outstanding_minor=2)
    await room.rewind(1, LN_0001="restore")
    assert await room.hash() == room.hashes[1]


async def test_an_edit_before_the_target_is_no_conflict_and_stays_protected(room: Room) -> None:
    await room.person(A, outstanding_minor=2)
    await room.agent(B, outstanding_minor=3)
    await room.rewind(2)
    assert await room.hash() == room.hashes[2]
    with pytest.raises(PersonEditedError):
        await room.agent(A, outstanding_minor=4)


async def test_a_restored_row_still_knows_the_older_edit_in_it(room: Room) -> None:
    await room.person(A, outstanding_minor=2)
    await room.person(A, outstanding_minor=3)
    await room.rewind(2, LN_0001="restore")
    # The first edit is back, so it is protected again: from the agent and from a silent rewind.
    with pytest.raises(PersonEditedError):
        await room.agent(A, outstanding_minor=4)
    await refused(RewindConflict, room.rewind(1))


async def test_an_edit_that_was_already_undone_is_no_conflict(room: Room) -> None:
    await room.agent(A, outstanding_minor=1)
    await room.person(A, outstanding_minor=2)
    await room.rewind(2, LN_0001="restore")
    await room.rewind(1)
    assert await room.hash() == room.hashes[1]


async def test_a_rewind_needs_a_current_screen(room: Room) -> None:
    await room.agent(A, outstanding_minor=1)
    await room.agent(B, outstanding_minor=1)
    request = RewindRequest(to_seq=1, head_seq=2)
    problem = await refused(StaleView, room.ledger.rewind(room.run_id, room.asha, request))
    assert problem.head_seq == 3  # type: ignore[attr-defined]


async def test_a_rewind_needs_a_paused_run_and_a_finished_one_can_go_on(room: Room) -> None:
    await room.agent(A, outstanding_minor=1)
    await room.set_status("running")
    await refused(RunNotPaused, room.rewind(1))
    await room.set_status("finished")
    await room.rewind(1)
    assert (await room.ledger.get_run(room.run_id)).status == "paused"


async def test_of_two_simultaneous_rewinds_one_wins(room: Room) -> None:
    await room.agent(A, outstanding_minor=1)
    request = RewindRequest(to_seq=1, head_seq=2)
    results = await asyncio.gather(
        *(room.ledger.rewind(room.run_id, user, request) for user in (room.asha, room.kabir)), return_exceptions=True
    )
    [error] = [result for result in results if isinstance(result, BaseException)]
    assert isinstance(error, ProblemError)
    assert isinstance(error.problem, StaleView)
    assert await room.head() == 3


async def test_a_choice_for_a_loan_without_a_conflict_is_refused(room: Room) -> None:
    await room.agent(A, outstanding_minor=1)
    await refused(InvalidInput, room.rewind(1, LN_0001="keep"))
    await refused(InvalidInput, room.rewind(2))


@pytest.mark.parametrize("seed", range(8))
async def test_random_histories_always_rewind_to_the_exact_ledger(pool: Pool, seed: int) -> None:
    from scripts.measure_rewind import random_trial

    assert await random_trial(await Room.open(pool), random.Random(seed), steps=15)


# --- Runs ----------------------------------------------------------------------------------------


async def test_runs_do_not_touch_each_other(room: Room, pool: Pool) -> None:
    other = await Room.open(pool)
    await room.agent(A, outstanding_minor=1)
    assert await other.hash() == other.hashes[1]
    assert await other.head() == 1


async def test_old_runs_are_deleted_with_everything_in_them(room: Room, pool: Pool) -> None:
    async with pool.connection() as conn:
        await conn.execute("UPDATE runs SET created_at = now() - interval '25 hours'")
    new = await Room.open(pool)
    assert await new.ledger.delete_old_runs() == [room.run_id]
    async with pool.connection() as conn:
        for table in ("runs", "events"):
            row = await (await conn.execute(f"SELECT count(*) AS n FROM {table}")).fetchone()
            assert row == {"n": 1}


async def test_the_database_itself_refuses_a_second_event_with_the_same_number(room: Room, pool: Pool) -> None:
    with pytest.raises(psycopg.errors.UniqueViolation):
        async with pool.connection() as conn:
            await conn.execute(
                "INSERT INTO events (run_id, seq, type, payload) VALUES (%s, 1, 'corrected', '{}')", (room.run_id,)
            )


async def test_a_loan_cannot_be_merged_into_one_that_is_closed(room: Room) -> None:
    await room.agent(A, merge_into=B)
    with pytest.raises(MergeTargetClosedError):
        await room.agent(B, merge_into=A)
    assert (await room.rows())[B].loan.status == "active"


async def test_the_agent_hears_that_somebody_else_merged_the_loan_first(
    room: Room, monkeypatch: pytest.MonkeyPatch
) -> None:
    duplicate, keep = next((i, a["merged_into"]) for i, a in SMALL.answers.items() if "merged_into" in a)
    before = await room.ledger.get_run(room.run_id)
    await room.agent(keep, merge_into=duplicate)
    await room.set_status("running")

    async def old_view(_: object) -> RunView:
        return before

    monkeypatch.setattr(room.ledger, "get_run", old_view)
    call = {"keep_id": keep, "duplicate_id": duplicate, "reason": "The same loan twice."}
    step = await use_tool(room.ledger, room.run_id, uuid4(), "merge_duplicate", json.dumps(call))
    assert (step.changes, step.result) == ([], f"Refused: {keep} was just merged into another loan.")
