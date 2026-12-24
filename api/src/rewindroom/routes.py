"""The /v1 routes. They check who is asking and pass the work on. No SQL and no rules here."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from rewindroom.agent.runner import Runner
from rewindroom.auth import Auth, Operator, SignedIn
from rewindroom.ledger import Ledger
from rewindroom.models import CorrectionRequest, Event, RewindRequest, RunView, Session, SignIn, User
from rewindroom.problems import (
    CannotStart,
    InvalidInput,
    ModelUnavailable,
    NotAllowed,
    NotFound,
    NotSignedIn,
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
