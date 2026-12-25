"""The model client against a pretend server."""

from typing import Any

import httpx
import pytest

from rewindroom.agent import llm
from rewindroom.agent.llm import ModelError, OpenAICompatibleModel, OutOfQuotaError, ToolCall
from rewindroom.config import Settings

GOOD = {"choices": [{"message": {"content": "hi"}}], "usage": {"prompt_tokens": 7, "completion_tokens": 2}}
PER_DAY = {"error": {"details": [{"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}}
PER_MINUTE = {"error": {"details": [{"quotaId": "GenerateRequestsPerMinutePerProject"}, {"retryDelay": "17s"}]}}


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    waited: list[float] = []

    async def no_sleep(seconds: float) -> None:
        waited.append(seconds)

    monkeypatch.setattr(llm.asyncio, "sleep", no_sleep)
    return waited


def model(*answers: tuple[int, Any]) -> tuple[OpenAICompatibleModel, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        status, body = answers[min(len(requests), len(answers)) - 1]
        return httpx.Response(status, json=body)

    client = httpx.AsyncClient(transport=httpx.MockTransport(answer), base_url="http://model/v1/")
    settings = Settings(_env_file=None, llm_model="m")  # type: ignore[call-arg]
    return OpenAICompatibleModel(settings, client), requests


async def test_a_daily_limit_is_reported_at_once(waits: list[float]) -> None:
    client, requests = model((429, PER_DAY))
    with pytest.raises(OutOfQuotaError):
        await client.complete([], [])
    assert (len(requests), waits) == (1, [])


async def test_a_limit_per_minute_is_waited_out(waits: list[float]) -> None:
    client, _ = model((429, PER_MINUTE), (200, GOOD))
    reply = await client.complete([], [])
    assert (reply.text, reply.input_tokens, reply.output_tokens) == ("hi", 7, 2)
    assert waits == [17.0]


async def test_hidden_thinking_is_counted() -> None:
    usage = {"prompt_tokens": 14, "completion_tokens": 1, "total_tokens": 317}
    client, _ = model((200, {**GOOD, "usage": usage}))
    assert (await client.complete([], [])).output_tokens == 303


async def test_a_wrong_key_is_not_tried_again(waits: list[float]) -> None:
    client, requests = model((401, {}))
    with pytest.raises(ModelError):
        await client.complete([], [])
    assert len(requests) == 1


async def test_a_busy_server_is_given_up_in_the_end(waits: list[float]) -> None:
    client, requests = model((503, {}))
    with pytest.raises(ModelError) as caught:
        await client.complete([], [])
    assert not isinstance(caught.value, OutOfQuotaError)
    assert len(requests) == 4


async def test_geminis_signature_is_kept() -> None:
    call = {"id": "1", "function": {"name": "f", "arguments": "{}"}, "extra_content": {"google": "signed"}}
    client, _ = model((200, {"choices": [{"message": {"content": None, "tool_calls": [call]}}]}))
    assert (await client.complete([], [])).tool_calls == [ToolCall("1", "f", "{}", {"google": "signed"})]


@pytest.mark.parametrize("body", [{}, {"choices": []}, [], {"choices": [{"message": {"tool_calls": [{}]}}]}])
async def test_an_answer_that_makes_no_sense(body: Any) -> None:
    client, _ = model((200, body))
    with pytest.raises(ModelError):
        await client.complete([], [])
