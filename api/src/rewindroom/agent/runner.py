"""Starts, pauses, resumes and recovers runs. One asyncio task for each run that is working."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from rewindroom.agent.graph import Proposal, build_graph, first_state, remember
from rewindroom.agent.llm import ChatModel, ModelError, OutOfQuotaError
from rewindroom.db import open_pool
from rewindroom.ledger import Ledger
from rewindroom.models import Loan, NextStep, PauseReason, Rewound, StepFinished, User
from rewindroom.problems import ModelUnavailable, ProblemError, QuotaExhausted, ServerBusy

log = logging.getLogger("rewindroom.runner")


@asynccontextmanager
async def open_checkpointer(url: str) -> AsyncIterator[AsyncPostgresSaver]:
    # LangGraph writes one statement at a time and expects each to be saved at once.
    async with open_pool(url, max_size=4, autocommit=True) as pool:
        # Checkpoints hold plain JSON values, so reading one may never build any other Python object.
        saver = AsyncPostgresSaver(pool, serde=JsonPlusSerializer(allowed_msgpack_modules=None))
        await saver.setup()
        yield saver


class Runner:
    def __init__(
        self,
        ledger: Ledger,
        model: ChatModel | None,
        checkpointer: AsyncPostgresSaver,
        *,
        max_active: int = 3,
        max_steps: int = 60,
    ) -> None:
        self._ledger = ledger
        self._model_name = model.name if model else "none"
        self._checkpointer = checkpointer
        self._max_active = max_active
        self._graph = build_graph(ledger, model, checkpointer, max_steps) if model else None
        self._tasks: dict[UUID, asyncio.Task[None]] = {}
        self._no_quota_until: datetime | None = None

    async def start(self, user: User, loans: Sequence[Loan]) -> UUID:
        self._check_can_start()
        for old in await self._ledger.delete_old_runs():
            await self._checkpointer.adelete_thread(str(old))
        run_id = await self._ledger.create_run(user, loans, self._model_name)
        self._launch(run_id)
        return run_id

    async def resume(self, run_id: UUID, user: User) -> None:
        self._check_can_start(run_id)
        await self._ledger.resume(run_id, user)
        self._launch(run_id)

    async def wait(self, run_id: UUID) -> None:
        """Until the run pauses or finishes."""
        if task := self._tasks.get(run_id):
            await task

    async def close(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task

    def _check_can_start(self, run_id: UUID | None = None) -> None:
        if self._graph is None:
            raise ProblemError(ModelUnavailable())
        if self._no_quota_until and datetime.now(UTC) < self._no_quota_until:
            raise ProblemError(QuotaExhausted(message="The AI model's free requests for today are used up."))
        if sum(not task.done() for key, task in self._tasks.items() if key != run_id) >= self._max_active:
            raise ProblemError(ServerBusy())

    def _launch(self, run_id: UUID) -> None:
        task = asyncio.create_task(self._work(run_id, self._tasks.get(run_id)))
        self._tasks[run_id] = task
        task.add_done_callback(lambda done: self._forget(run_id, done))

    def _forget(self, run_id: UUID, task: asyncio.Task[None]) -> None:
        if self._tasks.get(run_id) is task:
            del self._tasks[run_id]

    async def _work(self, run_id: UUID, before: asyncio.Task[None] | None) -> None:
        if before:  # a quick Resume can arrive while the last task is still on its way out
            await before
        reason: PauseReason
        try:
            await self._run_graph(run_id)
            return
        except OutOfQuotaError as error:
            log.warning("Run %s: %s", run_id, error)
            self._no_quota_until = _next_quota_day(datetime.now(UTC))
            reason = "quota_exhausted"
        except ModelError as error:
            log.warning("Run %s: %s", run_id, error)
            reason = "model_unavailable"
        except Exception:
            log.exception("Run %s broke", run_id)
            reason = "internal_error"
        await self._ledger.mark_paused(run_id, reason)

    async def _run_graph(self, run_id: UUID) -> None:
        assert self._graph is not None
        config: RunnableConfig = {"configurable": {"thread_id": str(run_id)}, "recursion_limit": 1_000}
        saved = await self._graph.aget_state(config)
        if saved.values:
            await self._follow_the_ledger(run_id, config, saved.values["heard_seq"])
        # None means: go on from the last checkpoint. An interrupted gate runs again and looks at the
        # pause flag afresh, so pausing twice in a row stops the same tool twice.
        await self._graph.ainvoke(None if saved.values else first_state(), config)

        state = await self._graph.aget_state(config)
        if state.next:
            await self._ledger.mark_paused(run_id, "requested", _next_step(state.values["proposal"]))
        else:
            await self._ledger.mark_finished(run_id, state.values["finished"], state.values["summary"])

    async def _follow_the_ledger(self, run_id: UUID, config: RunnableConfig, heard_seq: int) -> None:
        """After a rewind, goes back to the memory that fits the ledger. The event log says which one that is."""
        assert self._graph is not None
        events = await self._ledger.get_events(run_id, heard_seq)
        rewinds = [event for event in events if isinstance(event, Rewound)]
        if not rewinds:
            return
        step_id = str(rewinds[-1].agent_step_id) if rewinds[-1].agent_step_id else None
        history = [snapshot async for snapshot in self._graph.aget_state_history(config)]  # newest first
        # The oldest match is the moment right after that step, before anything else was heard.
        after = [s for s in history if s.next == ("decide",) and s.values.get("step_id") == step_id]
        if after:
            await self._graph.aupdate_state(after[-1].config, {"proposal": None, "finished": None}, as_node="act")
            return
        # The server stopped after the ledger was saved and before the agent's memory was.
        # The choice was saved before the step and the result is in the log, so the memory can be completed.
        chosen = next(s for s in history if (s.values.get("proposal") or {}).get("step_id") == step_id)
        done = next(
            event
            for event in await self._ledger.get_events(run_id, 0)
            if isinstance(event, StepFinished) and str(event.step_id) == step_id
        )
        memory = {**remember(chosen.values["proposal"], done), "finished": None}
        await self._graph.aupdate_state(chosen.config, memory, as_node="act")


def _next_step(proposal: Proposal) -> NextStep:
    try:
        arguments: Any = json.loads(proposal["arguments"])
    except json.JSONDecodeError:
        arguments = {}
    return NextStep(tool=proposal["tool"], arguments=arguments if isinstance(arguments, dict) else {})


def _next_quota_day(now: datetime) -> datetime:
    """Gemini counts days in Pacific time."""
    pacific = now.astimezone(ZoneInfo("America/Los_Angeles"))
    midnight = (pacific + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.astimezone(UTC)
