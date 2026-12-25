"""Records the run that plays on the first screen: `make capture-run`. It asks the real model from .env.

The agent, its answers and every event are real. The two people are demo accounts, played by this script:
Asha pauses and corrects a loan, Kabir pauses, rewinds and keeps Asha's correction. Whatever the agent then
does is what gets saved. Only a run that did not finish is thrown away.
"""

import asyncio
import json
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from uuid import UUID

from pydantic import TypeAdapter

from evals.own_database import with_own_database
from evals.run import DEMO_SEED
from evals.scoring import score
from rewindroom.agent.llm import OpenAICompatibleModel
from rewindroom.agent.runner import Runner, open_checkpointer
from rewindroom.auth import Auth
from rewindroom.config import Settings
from rewindroom.db import migrate, open_pool
from rewindroom.ledger import Ledger
from rewindroom.models import (
    CorrectionRequest,
    Event,
    Loan,
    LoanPatch,
    Resolution,
    RewindRequest,
    RunFinished,
    StepFinished,
    User,
)
from rewindroom.problems import ProblemError, RewindConflict
from rewindroom.seed import make_seed

FILE = Path(__file__).parents[2] / "web" / "src" / "recording" / "run.json"


async def capture(settings: Settings, model: OpenAICompatibleModel) -> None:
    seed = make_seed(DEMO_SEED)
    url = settings.database_url.get_secret_value()
    async with open_pool(url) as pool, open_checkpointer(url) as checkpointer:
        await migrate(pool, settings.migrations_dir)
        auth = Auth(pool, "x" * 32)
        await auth.add_demo_users()
        async with pool.connection() as conn:
            found = await (await conn.execute("SELECT id, name, role FROM users")).fetchall()
        people = {row["name"]: User(**row) for row in found}
        asha, kabir = people["Asha"], people["Kabir"]
        ledger = Ledger(pool, runs_per_day=1_000_000)
        runner = Runner(ledger, model, checkpointer, max_steps=settings.max_steps)

        run_id = await runner.start(asha, seed.loans)
        await _pause_after(ledger, runner, run_id, asha, corrections=2)
        back_to = (await _corrections(ledger, run_id))[-1].seq

        # A balance the agent has not come to yet.
        loan_id, answer = next(item for item in seed.answers.items() if "outstanding_minor" in item[1])
        version = next(row.version for row in (await ledger.get_run(run_id)).rows if row.loan.loan_id == loan_id)
        request = CorrectionRequest(loan_id=loan_id, expected_version=version, patch=LoanPatch(**answer))
        await ledger.correct(run_id, asha, request)
        await runner.resume(run_id, asha)

        await _pause_after(ledger, runner, run_id, kabir, corrections=5)
        await _rewind_keeping_edits(ledger, run_id, kabir, back_to)
        await runner.resume(run_id, kabir)
        await runner.wait(run_id)

        view, events = await ledger.get_run(run_id), await ledger.get_events(run_id)
    if not isinstance(events[-1], RunFinished) or events[-1].reason != "done":
        sys.exit("The run did not finish, so there is nothing to save. The log above says why.")
    result = score(seed, [row.loan for row in view.rows])
    fields = list(Loan.model_fields)
    data = {
        "about": "Made by `make capture-run`. Synthetic loans, a real model, people played by a script.",
        "captured_at": events[0].created_at.isoformat(),
        "model": model.name,
        "score": {"errors": result.errors, "fixed": result.fixed, "wrong_edits": result.wrong_edits},
        # Names once and then only values: 2,000 loans in a fraction of the size.
        "fields": fields,
        "loans": [[loan.model_dump(mode="json")[field] for field in fields] for loan in seed.loans],
        "events": TypeAdapter(list[Event]).dump_python(events, mode="json"),
    }
    FILE.parent.mkdir(exist_ok=True)
    FILE.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    seconds = (events[-1].created_at - events[0].created_at).total_seconds()
    print(f"{len(events)} events in {seconds:.0f} s, {result}, {FILE.stat().st_size // 1024} kB")


async def _corrections(ledger: Ledger, run_id: UUID) -> list[StepFinished]:
    return [e for e in await ledger.get_events(run_id) if isinstance(e, StepFinished) and e.changes]


async def _pause_after(ledger: Ledger, runner: Runner, run_id: UUID, user: User, corrections: int) -> None:
    async def is_there() -> bool:
        return len(await _corrections(ledger, run_id)) >= corrections

    await _until(is_there)
    await ledger.request_pause(run_id, user)
    await runner.wait(run_id)


async def _until(is_true: Callable[[], Awaitable[bool]]) -> None:
    async with asyncio.timeout(180):
        while not await is_true():  # noqa: ASYNC110 (a script, and the ledger is the only witness)
            await asyncio.sleep(0.1)


async def _rewind_keeping_edits(ledger: Ledger, run_id: UUID, user: User, to_seq: int) -> None:
    head = (await ledger.get_run(run_id)).head_seq
    try:
        await ledger.rewind(run_id, user, RewindRequest(to_seq=to_seq, head_seq=head))
    except ProblemError as refused:
        if not isinstance(refused.problem, RewindConflict):
            raise
        keep = [Resolution(loan_id=conflict.loan_id, action="keep") for conflict in refused.problem.conflicts]
        await ledger.rewind(run_id, user, RewindRequest(to_seq=to_seq, head_seq=head, resolutions=keep))


async def main() -> None:
    settings = with_own_database(Settings(), "eval")
    if not settings.has_model:
        sys.exit("Set REWINDROOM_LLM_BASE_URL, REWINDROOM_LLM_API_KEY and REWINDROOM_LLM_MODEL in .env first.")
    model = OpenAICompatibleModel(settings)
    try:
        await capture(settings, model)
    finally:
        await model.close()


if __name__ == "__main__":
    asyncio.run(main())
