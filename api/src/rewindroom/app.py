"""The web server."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.routing import Route

from rewindroom.agent.llm import ChatModel, OpenAICompatibleModel
from rewindroom.agent.runner import Runner, open_checkpointer
from rewindroom.auth import Auth
from rewindroom.config import Settings
from rewindroom.db import migrate, open_pool
from rewindroom.ledger import Ledger
from rewindroom.live import Hub, RoomMessage
from rewindroom.mcp import McpEndpoint, open_mcp
from rewindroom.problems import STATUS, FieldProblem, InvalidInput, Problem, ProblemError
from rewindroom.routes import router


class Health(BaseModel):
    status: Literal["ok"]


def create_app(settings: Settings | None = None, *, model: ChatModel | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        url = settings.database_url.get_secret_value()
        own_model = OpenAICompatibleModel(settings) if model is None and settings.has_model else None
        async with open_pool(url) as pool, open_checkpointer(url) as checkpointer:
            await migrate(pool, settings.migrations_dir)
            app.state.auth = Auth(pool, settings.token_secret.get_secret_value())
            await app.state.auth.add_demo_users()
            app.state.hub = hub = Hub()
            app.state.ledger = ledger = Ledger(pool, settings.runs_per_day, hub.publish)
            app.state.runner = runner = Runner(
                ledger,
                model or own_model,
                checkpointer,
                max_active=settings.max_active_runs,
                max_steps=settings.max_steps,
            )
            await ledger.pause_abandoned_runs()
            try:
                async with open_mcp(ledger, settings.allowed_origins) as app.state.mcp:
                    yield
            finally:
                await runner.close()
                if own_model:
                    await own_model.close()

    app = FastAPI(title="RewindRoom API", version="0.1.0", lifespan=lifespan)
    # A ledger is about 740 kB of JSON, or 78 kB compressed, and Render's free plan limits outgoing data.
    app.add_middleware(GZipMiddleware, minimum_size=1_000, compresslevel=5)
    # The page is on Vercel and the API on Render, so the browser asks for permission first.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(ProblemError)
    async def on_problem(_: Request, error: ProblemError) -> JSONResponse:
        return _answer(error.problem)

    @app.exception_handler(RequestValidationError)
    async def on_invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
        fields = [
            FieldProblem(path=".".join(str(part) for part in item["loc"][1:]), message=item["msg"])
            for item in error.errors()
        ]
        return _answer(InvalidInput(message="Some values are not valid.", fields=fields))

    @app.get("/healthz", operation_id="getHealth")
    async def health() -> Health:
        """Is the process up? Leaves the database alone: Render asks all the time, and Neon should sleep."""
        return Health(status="ok")

    # OpenAPI has no words for WebSockets. Listed as a webhook, the messages still get generated types.
    @app.webhooks.get("roomMessage", operation_id="roomMessage")
    async def room_message() -> RoomMessage:  # type: ignore[empty-body]
        """What the server sends on `/v1/runs/{run_id}/ws`."""

    app.include_router(router)
    app.router.routes.append(Route("/mcp", McpEndpoint()))
    return app


def _answer(problem: Problem) -> JSONResponse:
    return JSONResponse(problem.model_dump(mode="json"), STATUS[type(problem)])
