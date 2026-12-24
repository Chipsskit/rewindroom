"""Models for tests that need one to misbehave, or need something to happen at an exact moment."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from evals.stand_in import StandIn

from rewindroom.agent.llm import Message, ModelError, Reply


class BrokenModel:
    name = "broken"

    async def complete(self, messages: list[Message], tools: list[dict[str, Any]]) -> Reply:
        raise ModelError("The model server cannot be reached")


class EndlessModel:
    name = "endless"

    async def complete(self, messages: list[Message], tools: list[dict[str, Any]]) -> Reply:
        await asyncio.Event().wait()
        raise AssertionError


class WatchedModel:
    """The stand-in, with something that happens while it is thinking about request number N."""

    name = "watched"

    def __init__(self) -> None:
        self.requests: list[list[Message]] = []
        self.during: dict[int, Callable[[], Awaitable[Any]]] = {}
        self.answers: dict[int, Reply] = {}
        self._inner = StandIn()

    async def complete(self, messages: list[Message], tools: list[dict[str, Any]]) -> Reply:
        self.requests.append(messages)
        number = len(self.requests)
        if number in self.during:
            await self.during[number]()
        return self.answers.get(number) or await self._inner.complete(messages, tools)
