"""Is the ledger really the same after a rewind? `make measure-rewind` writes docs/measurements/rewind.json.

Each trial makes a random history on a full ledger: agent steps, people's edits, and rewinds in between.
Then it rewinds to a random earlier event and compares the hash with the one from that moment. It empties nothing
and uses its own runs in the test database.
"""

import asyncio
import json
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from functools import partial
from pathlib import Path

from tests.room import Room

from rewindroom.auth import Auth
from rewindroom.config import Settings
from rewindroom.db import migrate, open_pool
from rewindroom.problems import ProblemError, RewindConflict
from rewindroom.seed import make_seed

TRIALS = 100
STEPS = 15
WORKERS = 4
RESULT = Path(__file__).parents[2] / "docs" / "measurements" / "rewind.json"


async def _rewind(room: Room, to_seq: int) -> None:
    """Rewinds, and restores the older row wherever a person's edit is in the way."""
    try:
        await room.rewind(to_seq)
    except ProblemError as error:
        if not isinstance(error.problem, RewindConflict):
            raise
        await room.rewind(to_seq, **{c.loan_id.replace("-", "_"): "restore" for c in error.problem.conflicts})


async def random_trial(room: Room, rng: random.Random, steps: int = STEPS) -> bool:
    """True when every rewind in this history gave back the exact ledger."""
    # Few loans and many writes, so the same rows are changed again and again.
    loan_ids = rng.sample(sorted(await room.rows()), 4)
    for number in range(1, steps + 1):
        head = await room.head()
        kind = rng.choices(["agent", "person", "rewind"], [5, 3, 2])[0]
        if kind == "rewind" and head > 1:
            target = rng.randrange(1, head)
            await _rewind(room, target)
            if await room.hash() != room.hashes[target]:
                return False
            continue
        rows = await room.rows()
        loan_id = rng.choice(loan_ids)
        amount = number * 1_000_003  # new every time, so no write is a repetition
        if kind == "agent" and rows[loan_id].person_seq is None:
            await room.agent(loan_id, outstanding_minor=amount)
        else:
            await room.person(loan_id, rng.choice([room.asha, room.kabir]), outstanding_minor=amount)
    target = rng.randrange(1, await room.head())
    await _rewind(room, target)
    return await room.hash() == room.hashes[target]


async def _prepare(url: str) -> None:
    async with open_pool(url) as pool:
        await migrate(pool, Settings().migrations_dir)
        await Auth(pool, "x" * 32).add_demo_users()


async def _run_trials(url: str, seeds: range) -> int:
    loans = make_seed().loans
    async with open_pool(url, max_size=2) as pool:
        return sum([await random_trial(await Room.open(pool, loans), random.Random(seed)) for seed in seeds])


def _worker(url: str, first: int) -> int:
    return asyncio.run(_run_trials(url, range(first, TRIALS, WORKERS)))


def main(url: str) -> None:
    started = time.perf_counter()
    asyncio.run(_prepare(url))
    with ProcessPoolExecutor(WORKERS) as workers:
        exact = sum(workers.map(partial(_worker, url), range(WORKERS)))
    result = {
        "what": "random histories whose final rewind, and every rewind before it, gave back the exact ledger",
        "exact": exact,
        "trials": TRIALS,
        "loans": len(make_seed().loans),
        "actions_per_trial": STEPS,
        "measured_on": f"{datetime.now().astimezone():%Y-%m-%d}",
        "machine": f"{platform.system()} {platform.machine()}, Postgres in Docker",
        "seconds": round(time.perf_counter() - started),
    }
    RESULT.parent.mkdir(exist_ok=True)
    RESULT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    sys.exit(exact != TRIALS)


if __name__ == "__main__":
    main(sys.argv[1])
