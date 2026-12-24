"""The web server."""

from typing import Literal

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from rewindroom.config import Settings


class Health(BaseModel):
    status: Literal["ok"]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="RewindRoom API", version="0.1.0")
    # The page is on Vercel and the API on Render, so the browser asks for permission first.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.get("/healthz", operation_id="getHealth")
    async def health() -> Health:
        """Is the process up? Leaves the database alone: Render asks all the time, and Neon should sleep."""
        return Health(status="ok")

    return app
