"""The agent with a real database and real checkpoints. Only the model is a stand-in."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import pytest
from evals.scoring import score

from rewindroom.agent import graph as graph_module
from rewindroom.agent.llm import ModelError, OutOfQuotaError, Reply, ToolCall
from rewindroom.agent.runner import Runner, open_checkpointer
from rewindroom.config import Settings
from rewindroom.db import Pool
from rewindroom.ledger import Ledger
from rewindroom.models import (
    CorrectionRequest,
    Event,
    LoanPatch,
    Paused,
    Resolution,
    RewindRequest,
    RunFinished,
    StepFinished,
    User,
)
from rewindroom.problems import ProblemError, QuotaExhausted, RunNotPaused, ServerBusy
from tests.models import EndlessModel, WatchedModel
from tests.room import SMALL, find_user


@dataclass
class Live:
    """One run with its runner, and short names for what the people do."""

    ledger: Ledger
    runner: Runner
    model: WatchedModel
    asha: User
    run_id: UUID = field(init=False)

    async def start(self) -> None:
        self.run_id = await self.runner.start(self.asha, SMALL.loans)

    async def play(self) -> list[Event]:
        """Starts, waits until the run stops, and returns its events."""
        await self.start()
        return await self.until_stopped()

    async def until_stopped(self) -> list[Event]:
        await self.runner.wait(self.run_id)
        return await self.events()

    async def resume(self) -> list[Event]:
        await self.runner.resume(self.run_id, self.asha)
        return await self.until_stopped()

    async def events(self) -> list[Event]:
        return await self.ledger.get_events(self.run_id)

    async def steps(self) -> list[StepFinished]:
        return [event for event in await self.events() if isinstance(event, StepFinished)]

    async def pause(self) -> None:
        await self.ledger.request_pause(self.run_id, self.asha)

    async def correct(self, loan_id: str, **patch: Any) -> None:
        rows = {row.loan.loan_id: row for row in (await self.ledger.get_run(self.run_id)).rows}
        request = CorrectionRequest(loan_id=loan_id, expected_version=rows[loan_id].version, patch=LoanPatch(**patch))
        await self.ledger.correct(self.run_id, self.asha, request)

    async def rewind(self, to_seq: int, restore: tuple[str, ...] = ()) -> None:
        head = (await self.ledger.get_run(self.run_id)).head_seq
        choices = [Resolution(loan_id=loan_id, action="restore") for loan_id in restore]
        await self.ledger.rewind(
            self.run_id, self.asha, RewindRequest(to_seq=to_seq, head_seq=head, resolutions=choices)
        )

    async def score(self) -> tuple[int, int]:
        result = score(SMALL, [row.loan for row in (await self.ledger.get_run(self.run_id)).rows])
        return result.fixed, result.wrong_edits


@pytest.fixture
async def live(pool: Pool, settings: Settings) -> AsyncIterator[Live]:
    async with open_checkpointer(settings.database_url.get_secret_value()) as checkpointer:
        ledger, model = Ledger(pool), WatchedModel()
        runner = Runner(ledger, model, checkpointer)
        yield Live(ledger, runner, model, await find_user(pool, "Asha"))
        await runner.close()


ERRORS = len(SMALL.answers)
WRONG_CURRENCY = sorted(i for i, answer in SMALL.answers.items() if "currency" in answer)


async def test_a_run_repairs_every_error_and_leaves_the_decoys_alone(live: Live) -> None:
    events = await live.play()
    assert await live.score() == (ERRORS, 0)
    last = events[-1]
    assert isinstance(last, RunFinished)
    assert (last.reason, last.summary) == ("done", "The ledger is repaired.")
    assert (await live.ledger.get_run(live.run_id)).status == "finished"


# --- Pause ---------------------------------------------------------------------------------------


async def test_a_pause_stops_before_the_tool_the_model_has_just_chosen(live: Live) -> None:
    live.model.during[3] = live.pause
    events = await live.play()
    assert len(await live.steps()) == 2  # request 3 was answered, and its tool did not run
    paused = events[-1]
    assert isinstance(paused, Paused)
    assert paused.reason == "requested"
    assert paused.next_step is not None
    assert paused.next_step.tool == "correct_field"

    await live.resume()
    third = (await live.steps())[2]
    assert (third.tool, third.arguments) == (paused.next_step.tool, paused.next_step.arguments)
    assert await live.score() == (ERRORS, 0)


async def test_an_unchanged_ledger_costs_no_second_model_request(live: Live) -> None:
    live.model.during[3] = live.pause
    await live.play()
    await live.resume()
    whole_run = len(await live.steps()) + 1  # one request for each step, and one to finish
    assert len(live.model.requests) == whole_run


async def test_pausing_again_right_after_resuming_stops_the_same_tool(
    live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    live.model.during[3] = live.pause
    await live.play()

    paused_again = asyncio.Event()
    look = live.ledger.is_pause_requested

    async def look_after_the_pause(run_id: UUID) -> bool:
        await paused_again.wait()  # otherwise the resumed agent may look first and rightly use the tool
        return await look(run_id)

    monkeypatch.setattr(live.ledger, "is_pause_requested", look_after_the_pause)
    await live.runner.resume(live.run_id, live.asha)
    await live.pause()
    paused_again.set()
    await live.until_stopped()
    assert len(await live.steps()) == 2
    assert (await live.ledger.get_run(live.run_id)).status == "paused"


# --- Corrections ---------------------------------------------------------------------------------


@pytest.mark.parametrize("while_paused", [True, False])
async def test_a_correction_makes_the_agent_decide_again_and_is_respected(live: Live, while_paused: bool) -> None:
    loan_id = WRONG_CURRENCY[1]  # request 3 is about to choose a repair for it

    async def act() -> None:
        if while_paused:
            await live.pause()
        else:
            await live.correct(loan_id, currency="EUR", outstanding_minor=5)

    live.model.during[3] = act
    await live.play()
    if while_paused:
        await live.correct(loan_id, currency="EUR", outstanding_minor=5)
        await live.resume()

    assert f"A person edited these loans: {loan_id}." in live.model.requests[3][-1]["content"]
    assert "Your next call, correct_field with" in live.model.requests[3][-1]["content"]
    told = [m for request in live.model.requests[4:] for m in request[-1:] if "Your next call" in m["content"]]
    assert told == [], "it is said once, and after that it is only history"
    rows = {row.loan.loan_id: row.loan for row in (await live.ledger.get_run(live.run_id)).rows}
    assert (rows[loan_id].currency, rows[loan_id].outstanding_minor) == ("EUR", 5)
    assert all(step.arguments.get("loan_id") != loan_id for step in await live.steps())


# --- Rewind --------------------------------------------------------------------------------------


async def test_after_a_rewind_the_agent_remembers_only_what_still_holds(live: Live) -> None:
    await live.play()
    steps = await live.steps()
    target = steps[2]
    await live.rewind(target.seq)
    asked = len(live.model.requests)
    await live.resume()

    first_request = live.model.requests[asked]
    results = [message["content"] for message in first_request if message["role"] == "tool"]
    assert results == [step.result for step in steps[:3]]
    assert "rewound the ledger" in first_request[-1]["content"]
    assert await live.score() == (ERRORS, 0)


async def test_a_rewind_to_the_start_and_another_rewind_after_it(live: Live) -> None:
    await live.play()
    await live.rewind(1)
    asked = len(live.model.requests)
    live.model.during[asked + 3] = live.pause
    await live.resume()
    assert not [m for m in live.model.requests[asked] if m["role"] == "tool"]

    newest = (await live.steps())[-1]
    await live.rewind(newest.seq)  # a step of the second attempt, not of the first
    asked = len(live.model.requests)
    await live.resume()
    assert len([m for m in live.model.requests[asked] if m["role"] == "tool"]) == 2
    assert await live.score() == (ERRORS, 0)


async def test_an_edit_that_was_rewound_is_not_reported_to_the_agent(live: Live) -> None:
    live.model.during[3] = live.pause
    await live.play()
    head = (await live.ledger.get_run(live.run_id)).head_seq
    await live.correct(WRONG_CURRENCY[0], currency="EUR")
    await live.rewind(head, restore=(WRONG_CURRENCY[0],))
    asked = len(live.model.requests)
    await live.resume()
    assert "A person edited" not in live.model.requests[asked][-1]["content"]
    assert await live.score() == (ERRORS, 0)


async def test_of_two_rewinds_in_a_row_the_last_one_counts(live: Live) -> None:
    await live.play()
    steps = await live.steps()
    await live.rewind(steps[4].seq)
    await live.rewind(steps[1].seq)
    asked = len(live.model.requests)
    await live.resume()
    results = [message["content"] for message in live.model.requests[asked] if message["role"] == "tool"]
    assert results == [step.result for step in steps[:2]]


async def test_a_rewind_also_removes_an_edit_the_agent_had_already_heard_of(live: Live) -> None:
    first, second = "LN-0001", "LN-0002"
    live.model.during[3] = lambda: live.correct(first, outstanding_minor=5)
    live.model.during[4] = lambda: live.correct(second, outstanding_minor=5)  # by now it knows the first
    live.model.during[5] = live.pause
    await live.play()
    assert first in live.model.requests[4][-2]["content"]

    await live.rewind((await live.steps())[-1].seq, restore=(first, second))
    asked = len(live.model.requests)
    await live.resume()
    assert not [m for m in live.model.requests[asked] if "A person edited" in m["content"]]


async def test_a_finished_run_needs_a_rewind_before_it_goes_on(live: Live) -> None:
    await live.play()
    with pytest.raises(ProblemError) as caught:
        await live.resume()
    assert isinstance(caught.value.problem, RunNotPaused)


# --- When something breaks -----------------------------------------------------------------------


async def test_a_step_cut_off_after_its_commit_is_not_done_twice(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    use_tool, calls = graph_module.use_tool, 0

    async def dies_once(*args: Any) -> StepFinished:
        nonlocal calls
        calls += 1
        event = await use_tool(*args)
        if calls == 3:  # the ledger is saved, LangGraph's checkpoint is not
            raise RuntimeError("power cut")
        return event

    monkeypatch.setattr(graph_module, "use_tool", dies_once)
    events = await live.play()
    assert isinstance(events[-1], Paused)
    assert events[-1].reason == "internal_error"
    await live.resume()
    steps = await live.steps()
    assert calls == len(steps) + 1
    assert await live.score() == (ERRORS, 0)


@pytest.mark.parametrize("went_on", [False, True])
async def test_a_rewind_to_a_step_whose_checkpoint_was_lost(
    live: Live, monkeypatch: pytest.MonkeyPatch, went_on: bool
) -> None:
    use_tool, calls = graph_module.use_tool, 0

    async def dies_once(*args: Any) -> StepFinished:
        nonlocal calls
        calls += 1
        event = await use_tool(*args)
        if calls == 3:
            raise RuntimeError("power cut")
        return event

    monkeypatch.setattr(graph_module, "use_tool", dies_once)
    await live.play()
    steps = await live.steps()
    if went_on:  # the agent took another way first, so its newest memory is not the one we need
        await live.rewind(steps[0].seq)
        live.model.during[len(live.model.requests) + 2] = live.pause
        await live.resume()
    await live.rewind(steps[2].seq)
    asked = len(live.model.requests)
    await live.resume()
    results = [message["content"] for message in live.model.requests[asked] if message["role"] == "tool"]
    assert results == [step.result for step in steps]
    assert await live.score() == (ERRORS, 0)


async def test_a_model_that_comes_back_can_go_on(live: Live) -> None:
    async def fail() -> None:
        raise ModelError("busy")

    live.model.during[4] = fail
    events = await live.play()
    assert isinstance(events[-1], Paused)
    assert events[-1].reason == "model_unavailable"
    await live.resume()
    assert await live.score() == (ERRORS, 0)


async def test_used_up_quota_pauses_the_run_and_refuses_new_ones(live: Live) -> None:
    async def fail() -> None:
        raise OutOfQuotaError("429")

    live.model.during[2] = fail
    events = await live.play()
    assert isinstance(events[-1], Paused)
    assert events[-1].reason == "quota_exhausted"
    for attempt in (live.start, live.resume):
        with pytest.raises(ProblemError) as caught:
            await attempt()
        assert isinstance(caught.value.problem, QuotaExhausted)
    assert (await live.ledger.get_run(live.run_id)).status == "paused"


async def test_the_step_limit_also_counts_rewound_steps(live: Live, pool: Pool, settings: Settings) -> None:
    async with open_checkpointer(settings.database_url.get_secret_value()) as checkpointer:
        live.runner = Runner(live.ledger, live.model, checkpointer, max_steps=4)
        events = await live.play()
        assert isinstance(events[-1], RunFinished)
        assert events[-1].reason == "step_limit"
        await live.rewind(1)
        await live.resume()
        assert len(await live.steps()) == 4


async def test_only_a_few_runs_work_at_the_same_time(live: Live, settings: Settings) -> None:
    async with open_checkpointer(settings.database_url.get_secret_value()) as checkpointer:
        runner = Runner(live.ledger, EndlessModel(), checkpointer, max_active=2)
        for _ in range(2):
            await runner.start(live.asha, SMALL.loans)
        with pytest.raises(ProblemError) as caught:
            await runner.start(live.asha, SMALL.loans)
        assert isinstance(caught.value.problem, ServerBusy)
        await runner.close()


async def test_deleting_a_run_deletes_its_checkpoints(live: Live, pool: Pool) -> None:
    await live.play()
    old = live.run_id
    async with pool.connection() as conn:
        await conn.execute("UPDATE runs SET created_at = now() - interval '25 hours'")
    await live.play()
    async with pool.connection() as conn:
        rows = await (await conn.execute("SELECT DISTINCT thread_id FROM checkpoints")).fetchall()
    assert str(old) not in {row["thread_id"] for row in rows}
    assert str(live.run_id) in {row["thread_id"] for row in rows}


# --- What the model sends ------------------------------------------------------------------------


async def test_of_several_calls_in_one_answer_only_the_first_runs(live: Live) -> None:
    calls = [ToolCall(f"c{i}", "read_loan", f'{{"loan_id": "LN-000{i}"}}', {"signature": i}) for i in (1, 2)]
    live.model.answers[1] = Reply("", calls)
    await live.play()
    assert [step.arguments for step in await live.steps()][:2] == [{"loan_id": "LN-0001"}, {"check": "currency"}]
    [sent_back] = live.model.requests[1][-2]["tool_calls"]
    assert (sent_back["id"], sent_back["extra_content"]) == ("c1", {"signature": 1})


async def test_a_wrong_call_gets_an_explanation_and_the_run_goes_on(live: Live) -> None:
    live.model.answers[1] = Reply("", [ToolCall("a", "delete_everything", "{}")])
    live.model.answers[2] = Reply("", [ToolCall("b", "read_loan", "not json")])
    await live.play()
    first, second, *_ = await live.steps()
    assert "There is no tool 'delete_everything'" in first.result
    assert "loan_id: Field required" in second.result
    assert await live.score() == (ERRORS, 0)
