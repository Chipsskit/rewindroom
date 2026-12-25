"""Writes contract/history.json: one real history, replayed by the Python and by the TypeScript tests.

Both have to reach the same ledger after every event. Run `make shared-history` when the events change.
"""

import asyncio
import json
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from rewindroom.auth import Auth
from rewindroom.config import Settings
from rewindroom.db import migrate, open_pool
from rewindroom.models import Event, LedgerRow, RunView
from tests.room import Room

FILE = Path(__file__).parents[2] / "contract" / "history.json"
_rows, _events = TypeAdapter(list[LedgerRow]), TypeAdapter(list[Event])


async def make() -> dict[str, Any]:
    url = "postgresql://rewindroom:rewindroom@localhost:5433/rewindroom_test"
    async with open_pool(url) as pool:
        await migrate(pool, Settings().migrations_dir)
        await Auth(pool, "x" * 32).add_demo_users()
        room = await Room.open(pool)
        views: dict[int, RunView] = {}

        async def look() -> None:
            view = await room.ledger.get_run(room.run_id)
            views[view.head_seq] = view

        await look()  # 1: started
        await room.agent("LN-0001", currency="USD")  # 2
        await look()
        await room.person("LN-0002", outstanding_minor=-700)  # 3
        await look()
        await room.agent("LN-0001", outstanding_minor=5)  # 4: the same loan again
        await look()
        await room.agent("LN-0004", merge_into="LN-0003")  # 5
        await look()
        await room.person("LN-0001", room.kabir, matures_on="2031-01-01")  # 6: on top of the agent's work
        await look()
        await room.rewind(2, LN_0001="keep", LN_0002="restore")  # 7
        await look()
        await room.agent("LN-0005", disbursed_on="2020-02-29")  # 8
        await look()
        await room.rewind(6)  # 9: undoes the rewind
        await look()
        await room.ledger.resume(room.run_id, room.asha)  # 10
        await room.ledger.request_pause(room.run_id, room.kabir)  # 11
        await look()
        await room.ledger.mark_paused(room.run_id, "requested")  # 12
        await look()
        events = await room.ledger.get_events(room.run_id)
    start = views[1].rows
    known = {row.loan.loan_id: row for row in start}
    return {
        "about": "Made by `make shared-history`. Synthetic data.",
        "start": _rows.dump_python(start, mode="json"),
        "events": _events.dump_python(events, mode="json"),
        "after": [
            {
                "seq": seq,
                "status": view.status,
                "pause_requested": view.pause_requested,
                # Only rows that differ from the start, to keep the file readable.
                "rows": _rows.dump_python([r for r in view.rows if r != known[r.loan.loan_id]], mode="json"),
            }
            for seq, view in views.items()
        ],
    }


if __name__ == "__main__":
    FILE.write_text(json.dumps(asyncio.run(make()), indent=1) + "\n", encoding="utf-8")
