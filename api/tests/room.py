"""A short way to say what the agent and the people do in one run."""

from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID, uuid4

from rewindroom.db import Pool
from rewindroom.ledger import AgentWrite, Ledger, Merge, ledger_hash
from rewindroom.models import (
    CorrectionRequest,
    Event,
    LedgerRow,
    LoanPatch,
    Resolution,
    RewindRequest,
    Rewound,
    StepFinished,
    User,
)
from rewindroom.seed import make_seed

SMALL = make_seed(size=60)


async def find_user(pool: Pool, name: str) -> User:
    async with pool.connection() as conn:
        row = await (await conn.execute("SELECT id, name, role FROM users WHERE name = %s", (name,))).fetchone()
    assert row is not None
    return User(**row)


@dataclass
class Room:
    pool: Pool
    ledger: Ledger
    run_id: UUID
    asha: User
    kabir: User
    hashes: dict[int, str] = field(default_factory=dict)  # the ledger's hash after each event

    @classmethod
    async def open(cls, pool: Pool, loans: Any = SMALL.loans) -> "Room":
        ledger = Ledger(pool, runs_per_day=10_000)
        asha = await find_user(pool, "Asha")
        room = cls(pool, ledger, await ledger.create_run(asha, loans, "test"), asha, await find_user(pool, "Kabir"))
        await room.set_status("paused")  # no agent here: the tests play its part
        await room.remember(1)
        return room

    async def remember(self, seq: int) -> None:
        self.hashes[seq] = await self.hash()

    async def rows(self) -> dict[str, LedgerRow]:
        return {row.loan.loan_id: row for row in (await self.ledger.get_run(self.run_id)).rows}

    async def hash(self) -> str:
        return ledger_hash((await self.ledger.get_run(self.run_id)).rows)

    async def head(self) -> int:
        return (await self.ledger.get_run(self.run_id)).head_seq

    async def set_status(self, status: str) -> None:
        async with self.pool.connection() as conn:
            await conn.execute("UPDATE runs SET status = %s WHERE id = %s", (status, self.run_id))

    async def agent(
        self, loan_id: str, *, step_id: UUID | None = None, merge_into: str | None = None, **patch: Any
    ) -> StepFinished:
        """The agent changes one loan. The run is running just for that moment."""
        row = (await self.rows())[loan_id]
        write = AgentWrite(loan_id, row.version, Merge(merge_into) if merge_into else LoanPatch(**patch))
        await self.set_status("running")
        try:
            event = await self.ledger.record_step(
                self.run_id, step_id or uuid4(), tool="correct_field", arguments={}, result="Done.", writes=[write]
            )
        finally:
            await self.set_status("paused")
        await self.remember(event.seq)
        return event

    async def person(self, loan_id: str, user: User | None = None, **patch: Any) -> Event:
        version = (await self.rows())[loan_id].version
        request = CorrectionRequest(loan_id=loan_id, expected_version=version, patch=LoanPatch(**patch))
        event = await self.ledger.correct(self.run_id, user or self.asha, request)
        await self.remember(event.seq)
        return event

    async def rewind(self, to_seq: int, **choices: Literal["keep", "restore"]) -> Rewound:
        """`choices` use LN_0001 for LN-0001, because Python names have no dashes."""
        request = RewindRequest(
            to_seq=to_seq,
            head_seq=await self.head(),
            resolutions=[Resolution(loan_id=k.replace("_", "-"), action=v) for k, v in choices.items()],
        )
        event = await self.ledger.rewind(self.run_id, self.asha, request)
        await self.remember(event.seq)
        return event
