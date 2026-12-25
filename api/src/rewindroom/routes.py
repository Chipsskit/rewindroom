"""The /v1 routes. They check who is asking and pass the work on. No SQL and no rules here."""

import asyncio
import logging
from contextlib import suppress
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ValidationError

from rewindroom.agent.runner import Runner
from rewindroom.auth import Auth, Operator, SignedIn
from rewindroom.ledger import Ledger
from rewindroom.live import Hello, Hub, Member, Pong, TooSlowError, follow
from rewindroom.models import CorrectionRequest, Event, RewindRequest, RunView, Session, SignIn, User
from rewindroom.problems import (
    CannotStart,
    InvalidInput,
    ModelUnavailable,
    NotAllowed,
    NotFound,
    NotSignedIn,
    ProblemError,
    RewindRefused,
    RunNotPaused,
    RunNotRunning,
    VersionConflict,
)
from rewindroom.seed import make_seed

Responses = dict[int | str, dict[str, Any]]
_SIGNED_IN: Responses = {401: {"model": NotSignedIn}, 422: {"model": InvalidInput}}
_RUN: Responses = {**_SIGNED_IN, 404: {"model": NotFound}}
_COMMAND: Responses = {**_RUN, 403: {"model": NotAllowed}}

_NEEDS_MODEL: Responses = {429: {"model": CannotStart}, 503: {"model": ModelUnavailable}}

router = APIRouter(prefix="/v1")
log = logging.getLogger("rewindroom.rooms")


def get_ledger(request: Request) -> Ledger:
    ledger: Ledger = request.app.state.ledger
    return ledger


def get_auth(request: Request) -> Auth:
    auth: Auth = request.app.state.auth
    return auth


def get_runner(request: Request) -> Runner:
    runner: Runner = request.app.state.runner
    return runner


LedgerDep = Annotated[Ledger, Depends(get_ledger)]
RunnerDep = Annotated[Runner, Depends(get_runner)]
AuthDep = Annotated[Auth, Depends(get_auth)]


class RunCreated(BaseModel):
    id: UUID


@router.post("/sessions", operation_id="signIn", responses=_SIGNED_IN)
async def sign_in(body: SignIn, auth: AuthDep) -> Session:
    return await auth.sign_in(body.email, body.password)


@router.get("/me", operation_id="getMe", responses={401: {"model": NotSignedIn}})
async def me(user: SignedIn) -> User:
    return user


@router.post(
    "/runs",
    operation_id="startRun",
    status_code=201,
    responses={401: {"model": NotSignedIn}, 403: {"model": NotAllowed}, **_NEEDS_MODEL},
)
async def start_run(user: Operator, runner: RunnerDep) -> RunCreated:
    return RunCreated(id=await runner.start(user, make_seed().loans))


@router.post(
    "/runs/{run_id}/pause",
    operation_id="pauseRun",
    status_code=202,
    responses={**_COMMAND, 409: {"model": RunNotRunning}},
)
async def pause(run_id: UUID, user: Operator, ledger: LedgerDep) -> None:
    """202, because the tool or model call that is under way finishes first. The `paused` event tells when."""
    await ledger.request_pause(run_id, user)


@router.post(
    "/runs/{run_id}/resume",
    operation_id="resumeRun",
    status_code=202,
    responses={**_COMMAND, **_NEEDS_MODEL, 409: {"model": RunNotPaused}},
)
async def resume(run_id: UUID, user: Operator, runner: RunnerDep) -> None:
    await runner.resume(run_id, user)


@router.get("/runs/{run_id}", operation_id="getRun", responses=_RUN)
async def get_run(run_id: UUID, _: SignedIn, ledger: LedgerDep) -> RunView:
    return await ledger.get_run(run_id)


@router.get("/runs/{run_id}/events", operation_id="getEvents", responses=_RUN)
async def get_events(
    run_id: UUID, _: SignedIn, ledger: LedgerDep, after: Annotated[int, Query(ge=0)] = 0
) -> list[Event]:
    return await ledger.get_events(run_id, after)


@router.post(
    "/runs/{run_id}/corrections",
    operation_id="correctLoan",
    responses={**_COMMAND, 409: {"model": VersionConflict}},
)
async def correct(run_id: UUID, user: Operator, body: CorrectionRequest, ledger: LedgerDep) -> Event:
    return await ledger.correct(run_id, user, body)


@router.post(
    "/runs/{run_id}/rewinds",
    operation_id="rewindRun",
    responses={**_COMMAND, 409: {"model": RewindRefused}},
)
async def rewind(run_id: UUID, user: Operator, body: RewindRequest, ledger: LedgerDep) -> Event:
    return await ledger.rewind(run_id, user, body)


# --- The live room -------------------------------------------------------------------------------

HELLO_WITHIN_SECONDS = 5
# The browser stops trying after the first two, and comes back after the others.
NOT_SIGNED_IN, NO_SUCH_RUN, TRY_AGAIN, OUR_FAULT = 4401, 4404, 1013, 1011


@router.websocket("/runs/{run_id}/ws")
async def room(socket: WebSocket, run_id: UUID) -> None:
    """Events and presence. Commands use the routes above, where they get status codes and typed errors."""
    ledger: Ledger = socket.app.state.ledger
    hub: Hub = socket.app.state.hub
    auth: Auth = socket.app.state.auth
    await socket.accept()
    try:
        async with asyncio.timeout(HELLO_WITHIN_SECONDS):
            hello = Hello.model_validate_json(await socket.receive_text())
        user = await auth.user_of(hello.token)
    except (TimeoutError, ValidationError, KeyError, ProblemError):
        await socket.close(NOT_SIGNED_IN)
        return
    except WebSocketDisconnect:
        return

    member = hub.join(run_id, user)
    sender = asyncio.create_task(_send(socket, ledger, run_id, member, hello.after_seq))
    try:
        while True:
            await socket.receive_text()  # only pings. They keep the free server awake while somebody watches
            member.offer(Pong())
    except (WebSocketDisconnect, KeyError):
        pass
    finally:
        hub.leave(run_id, member)
        sender.cancel()
        with suppress(asyncio.CancelledError):
            await sender


async def _send(socket: WebSocket, ledger: Ledger, run_id: UUID, member: Member, after: int) -> None:
    try:
        async for message in follow(ledger, run_id, member, after):
            await socket.send_text(message.model_dump_json())
    except WebSocketDisconnect:
        return
    except TooSlowError:
        code = TRY_AGAIN
    except ProblemError:
        code = NO_SUCH_RUN
    except Exception:
        log.exception("The room of run %s broke for one person", run_id)
        code = OUR_FAULT
    with suppress(RuntimeError, WebSocketDisconnect):  # the browser may have left already
        await socket.close(code)
