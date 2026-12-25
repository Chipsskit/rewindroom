"""The agent's exam: repair the seeded ledger, then compare with the planted mistakes.

record    one run with the real model from .env, saves its answers and its score
measure   many runs with the real model, for the numbers in the README
try       one run on another ledger, for work on the prompt and the tools. Saves nothing
gate      replays the saved answers and fails when the score got worse. No key needed. CI runs this
"""

import argparse
import asyncio
import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from evals.own_database import with_own_database
from evals.recorder import RecordedModel
from evals.scoring import Score, score
from rewindroom.agent.llm import ChatModel, Message, OpenAICompatibleModel, Reply
from rewindroom.agent.runner import Runner, open_checkpointer
from rewindroom.auth import DEMO_USERS, Auth
from rewindroom.config import Settings
from rewindroom.db import migrate, open_pool
from rewindroom.ledger import Ledger
from rewindroom.models import Event, Paused, RunFinished, User
from rewindroom.seed import make_seed

HERE = Path(__file__).parent
RECORDINGS = HERE / "recordings"
SAVED = HERE / "results" / "gate.json"
DEMO_SEED = 7  # the ledger of the live demo. Prompts and tools are tried on other ledgers


class UnfinishedError(Exception):
    """The run stopped early, so it has no fair score."""


class CountingModel:
    def __init__(self, inner: ChatModel) -> None:
        self.name = inner.name
        self._inner = inner
        self.calls = self.input_tokens = self.output_tokens = 0

    async def complete(self, messages: list[Message], tools: list[dict[str, Any]]) -> Reply:
        reply = await self._inner.complete(messages, tools)
        self.calls += 1
        self.input_tokens += reply.input_tokens
        self.output_tokens += reply.output_tokens
        return reply


@dataclass(frozen=True)
class Result:
    score: Score
    steps: int
    model_calls: int
    input_tokens: int
    output_tokens: int
    finished: str


async def examine(settings: Settings, model: ChatModel, seed_number: int = DEMO_SEED) -> Result:
    """One complete run on a fresh ledger, through the same runner the API uses."""
    seed = make_seed(seed_number)
    counting = CountingModel(model)
    url = settings.database_url.get_secret_value()
    async with open_pool(url) as pool, open_checkpointer(url) as checkpointer:
        await migrate(pool, settings.migrations_dir)
        await Auth(pool, "x" * 32).add_demo_users()
        async with pool.connection() as conn:
            row = await (await conn.execute("SELECT * FROM users WHERE email = %s", (DEMO_USERS[0][0],))).fetchone()
        assert row is not None
        ledger = Ledger(pool, runs_per_day=1_000_000)
        runner = Runner(ledger, counting, checkpointer, max_steps=settings.max_steps)
        run_id = await runner.start(User(**row), seed.loans)
        await runner.wait(run_id)
        view, events = await ledger.get_run(run_id), await ledger.get_events(run_id)
        steps = await ledger.count_steps(run_id)
    return Result(
        score=score(seed, [row.loan for row in view.rows]),
        steps=steps,
        model_calls=counting.calls,
        input_tokens=counting.input_tokens,
        output_tokens=counting.output_tokens,
        finished=_ending(events),
    )


def _ending(events: list[Event]) -> str:
    last = events[-1]
    if isinstance(last, Paused):
        raise UnfinishedError(f"The run stopped early: {last.reason}. The log above says why.")
    assert isinstance(last, RunFinished)
    return last.reason


def worse_than(saved: Score, fresh: Score) -> list[str]:
    problems = []
    if fresh.fixed < saved.fixed:
        problems.append(f"fixed {fresh.fixed} of {fresh.errors} errors, before {saved.fixed}")
    if fresh.wrong_edits > saved.wrong_edits:
        problems.append(f"{fresh.wrong_edits} wrong edits, before {saved.wrong_edits}")
    return problems


def _report(settings: Settings, model: str, results: list[Result]) -> dict[str, Any]:
    tokens_in, tokens_out = (sum(getattr(r, name) for r in results) for name in ("input_tokens", "output_tokens"))
    price_in, price_out = settings.llm_input_price, settings.llm_output_price
    known = price_in is not None and price_out is not None
    cost = (tokens_in * (price_in or 0) + tokens_out * (price_out or 0)) / 1_000_000 / len(results) if known else None
    return {
        "model": model,
        "extra_settings": settings.llm_extra_body,
        "measured_on": f"{datetime.now().astimezone():%Y-%m-%d}",
        "usd_per_run_at_paid_prices": round(cost, 4) if cost is not None else None,
        "runs": [asdict(result) for result in results],
    }


def _save(file: Path, data: dict[str, Any]) -> None:
    file.parent.mkdir(exist_ok=True)
    file.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(data, indent=2))


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("part", choices=("record", "measure", "try", "gate"))
    parser.add_argument("--runs", type=int, default=20, help="for measure")
    parser.add_argument("--seed", type=int, default=101, help="for try: which ledger")
    args = parser.parse_args()
    settings = with_own_database(Settings(), "eval")

    if args.part == "gate":
        if not SAVED.exists():
            sys.exit("There is no saved score yet. Run `make eval-record` with a model in .env.")
        saved = json.loads(SAVED.read_text(encoding="utf-8"))
        name = saved["model"]
        fresh = await examine(settings, RecordedModel(name, _recording(name)))
        print(f"{name}: {fresh.score}")
        if problems := worse_than(Score(**saved["runs"][0]["score"]), fresh.score):
            sys.exit("The agent got worse: " + "; ".join(problems))
        return

    if not settings.has_model:
        sys.exit("Set REWINDROOM_LLM_BASE_URL, REWINDROOM_LLM_API_KEY and REWINDROOM_LLM_MODEL in .env first.")
    model = OpenAICompatibleModel(settings)
    try:
        if args.part == "try":
            if args.seed == DEMO_SEED:
                sys.exit("This ledger is the exam. Choose another seed to practise.")
            print(json.dumps(_report(settings, model.name, [await examine(settings, model, args.seed)]), indent=2))
        elif args.part == "record":
            result = await examine(settings, RecordedModel(model.name, _recording(model.name), model))
            _save(SAVED, _report(settings, model.name, [result]))
        else:
            # One after another: free plans allow only a few requests a minute.
            results = [await examine(settings, model) for _ in range(args.runs)]
            file = HERE / "results" / f"measured-{model.name.replace('/', '_')}.json"
            _save(file, _report(settings, model.name, results))
    finally:
        await model.close()


def _recording(model: str) -> Path:
    return RECORDINGS / f"{model.replace('/', '_')}.jsonl"


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except UnfinishedError as error:
        sys.exit(str(error))
