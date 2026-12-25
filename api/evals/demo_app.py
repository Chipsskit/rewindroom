"""The real API with the scripted stand-in instead of an AI: `make demo`. No key and no quota needed.

The browser tests use it too. Every run says on the screen that no AI is at work.
"""

import asyncio
import os
from typing import Any

from fastapi import FastAPI

from evals.own_database import with_own_database
from evals.stand_in import StandIn
from rewindroom.agent.llm import Message, Reply
from rewindroom.app import create_app
from rewindroom.config import Settings


class SlowStandIn(StandIn):
    """Thinks for a moment, so people can watch and step in."""

    async def complete(self, messages: list[Message], tools: list[dict[str, Any]]) -> Reply:
        await asyncio.sleep(float(os.environ.get("REWINDROOM_DEMO_DELAY", "1.5")))
        return await super().complete(messages, tools)


def create_demo_app() -> FastAPI:
    return create_app(with_own_database(Settings(), "demo"), model=SlowStandIn())
