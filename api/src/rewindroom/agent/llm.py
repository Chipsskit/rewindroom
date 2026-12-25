"""One client for every model server that speaks the OpenAI chat format. Taken from FaultNote and made smaller.

New here: it tells "slow down" apart from "nothing left for today", because the page reacts differently.
"""

import asyncio
import random
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from rewindroom.config import Settings

Message = dict[str, Any]

_RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504}
_MAX_TRIES = 4
_MAX_WAIT_SECONDS = 40.0


class ModelError(Exception):
    """The model server gave no usable answer, even after retries."""


class OutOfQuotaError(ModelError):
    """The free requests of today are used up. Trying again only helps tomorrow."""


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str  # JSON written by the model, so it can be broken
    extra: dict[str, Any] | None = None  # Gemini signs its calls, and refuses the next step without the signature


@dataclass(frozen=True)
class Reply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


class ChatModel(Protocol):
    @property
    def name(self) -> str: ...

    async def complete(self, messages: list[Message], tools: list[dict[str, Any]]) -> Reply: ...


class OpenAICompatibleModel:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.name = settings.llm_model
        self._settings = settings
        key = settings.llm_api_key.get_secret_value()
        self._client = client or httpx.AsyncClient(
            base_url=settings.llm_base_url.rstrip("/") + "/",
            headers={"Authorization": f"Bearer {key}"} if key else {},
            timeout=httpx.Timeout(settings.llm_timeout_seconds, connect=10),
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def complete(self, messages: list[Message], tools: list[dict[str, Any]]) -> Reply:
        """Tries again when the server is busy. A wrong key will not get better, so it fails at once."""
        body = {
            "model": self.name,
            "messages": messages,
            "tools": tools,
            "temperature": 0,  # the same ledger should lead to the same repairs
            "max_tokens": self._settings.llm_max_output_tokens,
            **self._settings.llm_extra_body,
        }
        problem = ""
        for attempt in range(1, _MAX_TRIES + 1):
            wait = 2.0**attempt * random.uniform(0.5, 1)  # noqa: S311
            try:
                response = await self._client.post("chat/completions", json=body)
            except httpx.HTTPError as error:
                problem = f"The model server cannot be reached: {type(error).__name__}"
            else:
                if response.status_code == 200:
                    return _to_reply(response)
                problem = f"The model server answered {response.status_code}: {response.text[:300]}"
                if response.status_code == 429 and _is_daily_limit(response.text):
                    raise OutOfQuotaError(problem)
                if response.status_code not in _RETRY_STATUS:
                    raise ModelError(problem)
                wait = _asked_to_wait(response) or wait
            if attempt < _MAX_TRIES:
                await asyncio.sleep(min(wait, _MAX_WAIT_SECONDS))
        raise ModelError(problem)


def _to_reply(response: httpx.Response) -> Reply:
    try:
        data = response.json()
        message = data["choices"][0]["message"]
        usage = data.get("usage") or {}
        calls = [
            ToolCall(
                call.get("id") or f"call_{index}",
                call["function"]["name"],
                call["function"]["arguments"] or "{}",
                call.get("extra_content"),
            )
            for index, call in enumerate(message.get("tool_calls") or [])
        ]
        asked = usage.get("prompt_tokens") or 0
        # Gemini leaves its thinking out of `completion_tokens`, but it is paid for. The total has it.
        answered = max(usage.get("completion_tokens") or 0, (usage.get("total_tokens") or 0) - asked)
        return Reply(message.get("content") or "", calls, asked, answered)
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise ModelError("The model server sent an answer that cannot be read") from error


def _is_daily_limit(text: str) -> bool:
    """Gemini names the limit, such as `GenerateRequestsPerDayPerProjectPerModel`. Groq writes "requests per day"."""
    return re.search(r"per[\s_-]?day", text, re.IGNORECASE) is not None


def _asked_to_wait(response: httpx.Response) -> float | None:
    if found := re.search(r'"retryDelay":\s*"([\d.]+)s"', response.text):
        return float(found[1])
    try:
        return float(response.headers["retry-after"])
    except (KeyError, ValueError):
        return None
