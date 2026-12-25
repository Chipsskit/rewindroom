"""The ledger tools for other people's AI tools, over MCP (specification 2026-07-28), at `/mcp`.

The protocol keeps no session, so every call says which run it means, and every write says which version of
the loan it has read. A write counts as an edit of the signed-in person: the same rules, the same conflicts,
and everybody in the room sees it at once.
"""

import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version
from typing import Annotated, Any
from uuid import UUID

from mcp.server.caching import CacheHint
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field, ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from rewindroom.agent.tools import MAX_SUSPECTS, Check, LoanField, Rows, amount_due, suspects, why_no_merge
from rewindroom.auth import Auth
from rewindroom.ledger import Ledger, Merge, MergeTargetClosedError, RowWrite
from rewindroom.models import LedgerRow, Loan, LoanPatch, User
from rewindroom.problems import NotAllowed, NotSignedIn, ProblemError, VersionConflict

CALLS_PER_MINUTE = 120
_MAX_BODY = 64 * 1024  # a call is a few hundred bytes
_INSTRUCTIONS = """\
RewindRoom is a live room where an AI agent repairs a loan ledger. These tools let you help in one run.
Ask the person for the room's link: the id after `run=` is the `run_id`.
Look for suspects first, and read a loan's note before you change it: some unusual loans are correct.
Everybody in the room sees your changes at once, under the name of the person you work for, and can rewind them.
All loans are made up."""

RunId = Annotated[UUID, Field(description="The id after `run=` in the room's link.")]
Version = Annotated[int, Field(description="The `version` from when you last read the loan.")]
Reason = Annotated[str, Field(min_length=1, max_length=500, description="The evidence, in one sentence.")]


class LoanNow(BaseModel):
    loan: Loan
    version: int = Field(description="Send it back when you change this loan.")
    edited_by_person: bool = Field(description="A person or their tool changed it. Ask yours before you overwrite it.")
    amount_due_minor: int = Field(description="Principal plus charges minus repaid, for comparing.")


class Suspects(BaseModel):
    found: int
    shown: list[LoanNow] = Field(description=f"At most {MAX_SUSPECTS}.")


class Changed(BaseModel):
    step: int = Field(description="The step in the room's timeline. People can rewind to before it.")
    now: LoanNow


class RateLimit:
    """At most so many calls in any minute, for each person. In memory: there is one server."""

    def __init__(self, per_minute: int) -> None:
        self._per_minute = per_minute
        self._calls: defaultdict[UUID, deque[float]] = defaultdict(deque)

    def allows(self, user_id: UUID) -> bool:
        now, calls = time.monotonic(), self._calls[user_id]
        while calls and calls[0] <= now - 60:
            calls.popleft()
        if len(calls) >= self._per_minute:
            return False
        calls.append(now)
        return True


def build_server(ledger: Ledger, limit: RateLimit) -> MCPServer:
    hour = CacheHint(ttl_ms=3_600_000, scope="public")  # the tools are the same for everybody
    server = MCPServer(
        "rewindroom",
        title="RewindRoom",
        instructions=_INSTRUCTIONS,
        version=version("rewindroom"),
        cache_hints={"tools/list": hour, "server/discover": hour},
        subscriptions=False,  # nothing to subscribe to: the tools never change while the server runs
        log_level=None,
    )
    look = ToolAnnotations(read_only_hint=True, open_world_hint=False)
    # Not destructive: every change can be rewound.
    change = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)

    async def read(run_id: UUID, ctx: Context) -> tuple[User, Rows]:
        user = _user(ctx)
        if not limit.allows(user.id):
            raise ToolError(f"Too many calls. The limit is {CALLS_PER_MINUTE} a minute. Wait a moment.")
        try:
            run = await ledger.get_run(run_id)
        except ProblemError as error:
            raise ToolError(error.problem.message) from error
        return user, {row.loan.loan_id: row for row in run.rows}

    async def write(run_id: UUID, user: User, row: RowWrite, reason: str) -> Changed:
        if user.role != "operator":
            raise ToolError(NotAllowed().message)
        try:
            event = await ledger.edit(run_id, user, row, through="mcp", reason=reason)
        except MergeTargetClosedError as error:
            raise ToolError(f"Refused: {error} was just merged into another loan.") from error
        except ProblemError as error:
            hint = " Read it again before you decide." if isinstance(error.problem, VersionConflict) else ""
            raise ToolError(error.problem.message + hint) from error
        return Changed(step=event.seq, now=_now(event.changes[0].after))

    @server.tool(title="Find unusual loans", annotations=look)
    async def find_suspects(run_id: RunId, check: Check, ctx: Context) -> Suspects:
        """Runs one check over the whole ledger. Returns rows that look unusual, with their notes. Some are correct."""
        _, rows = await read(run_id, ctx)
        found = suspects(check, rows)
        return Suspects(found=len(found), shown=[_now(rows[loan.loan_id]) for loan in found[:MAX_SUSPECTS]])

    @server.tool(title="Read a loan", annotations=look)
    async def read_loan(run_id: RunId, loan_id: str, ctx: Context) -> LoanNow:
        """Reads one loan as it is now."""
        _, rows = await read(run_id, ctx)
        return _now(_get(rows, loan_id))

    @server.tool(title="Correct a loan", annotations=change)
    async def correct_field(
        run_id: RunId,
        loan_id: str,
        expected_version: Version,
        field: LoanField,
        value: Annotated[str, Field(description="Amounts as whole minor units, dates as YYYY-MM-DD.")],
        reason: Reason,
        ctx: Context,
    ) -> Changed:
        """Changes one field of one loan. Needs an Operator. Refused if the loan changed since you read it."""
        user, rows = await read(run_id, ctx)
        _get(rows, loan_id)
        try:
            patch = LoanPatch.model_validate({field: value})
        except ValidationError as error:
            raise ToolError(f"{value!r} is not a valid {field}: {error.errors()[0]['msg']}.") from None
        return await write(run_id, user, RowWrite(loan_id, expected_version, patch), reason)

    @server.tool(title="Merge a duplicate", annotations=change)
    async def merge_duplicate(
        run_id: RunId,
        keep_id: str,
        duplicate_id: str,
        expected_version: Annotated[int, Field(description="The `version` of the duplicate when you last read it.")],
        reason: Reason,
        ctx: Context,
    ) -> Changed:
        """Closes a row that is a second copy of another loan, and links it to the one that stays. Needs an Operator."""
        user, rows = await read(run_id, ctx)
        keep, duplicate = _get(rows, keep_id), _get(rows, duplicate_id)
        # An outdated view comes first: the person's change may be the reason why the merge no longer fits.
        if duplicate.version == expected_version and (refusal := why_no_merge(keep.loan, duplicate.loan)):
            raise ToolError(f"Refused: {refusal}")
        return await write(run_id, user, RowWrite(duplicate_id, expected_version, Merge(into=keep_id)), reason)

    return server


def _get(rows: Rows, loan_id: str) -> LedgerRow:
    if loan_id not in rows:
        raise ToolError(f"There is no loan {loan_id!r}.")
    return rows[loan_id]


def _now(row: LedgerRow) -> LoanNow:
    return LoanNow(
        loan=row.loan,
        version=row.version,
        edited_by_person=row.person_seq is not None,
        amount_due_minor=amount_due(row.loan),
    )


def _user(ctx: Context) -> User:
    request: Any = ctx.request_context.request
    user = request.state.user
    assert isinstance(user, User)
    return user


# --- HTTP ----------------------------------------------------------------------------------------


@asynccontextmanager
async def open_mcp(ledger: Ledger, allowed_origins: list[str]) -> AsyncIterator[StreamableHTTPSessionManager]:
    server = build_server(ledger, RateLimit(CALLS_PER_MINUTE))
    # Only its session manager is used: the route belongs to our own app, which checks the sign-in.
    server.streamable_http_app(
        stateless_http=True,  # also for clients of the older protocol, which may still say hello first
        json_response=True,
        max_request_body_size=_MAX_BODY,
        # A web page of somebody else may not call this, even from a browser that has a token.
        # The host is not checked: Render only passes on requests for its own address.
        transport_security=TransportSecuritySettings(allowed_origins=allowed_origins, validate_host=False),
    )
    async with server.session_manager.run():
        yield server.session_manager


class McpEndpoint:
    """Checks who is calling, before the protocol starts."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope)
        auth: Auth = request.app.state.auth
        kind, _, token = request.headers.get("authorization", "").partition(" ")
        try:
            if kind.lower() != "bearer":
                raise ProblemError(NotSignedIn())
            request.state.user = await auth.user_of(token)
        except ProblemError as error:
            answer = JSONResponse(error.problem.model_dump(), 401, {"WWW-Authenticate": "Bearer"})
            await answer(scope, receive, send)
            return
        manager: StreamableHTTPSessionManager = request.app.state.mcp
        await manager.handle_request(scope, receive, send)
