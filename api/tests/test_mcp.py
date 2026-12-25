"""The MCP server as another AI tool sees it: the official client, over real HTTP, with a real database behind it."""

import asyncio
import json
import threading
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import httpx
import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from rewindroom import mcp as our_mcp
from rewindroom.app import create_app
from rewindroom.auth import DEMO_PASSWORD
from rewindroom.config import Settings
from tests.models import BrokenModel

MODERN = "2026-07-28"
WHY = "The note says so."


@dataclass
class Site:
    url: str

    def token(self, name: str) -> dict[str, str]:
        body = {"email": f"{name}@demo.example", "password": DEMO_PASSWORD}
        return {"Authorization": f"Bearer {httpx.post(f'{self.url}/v1/sessions', json=body).json()['token']}"}

    def events(self, run_id: str) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = httpx.get(
            f"{self.url}/v1/runs/{run_id}/events", headers=self.token("asha")
        ).json()
        return events

    @asynccontextmanager
    async def connect(self, name: str, mode: Any = "auto") -> AsyncIterator[Client]:
        async with (
            httpx2.AsyncClient(headers=self.token(name)) as http,
            Client(streamable_http_client(f"{self.url}/mcp", http_client=http), mode=mode) as client,
        ):
            yield client


@pytest.fixture
def site(settings: Settings) -> Iterator[Site]:
    app = create_app(settings, model=BrokenModel())
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "The server did not start"
        time.sleep(0.02)
    yield Site(f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}")
    server.should_exit = True
    thread.join()


@pytest.fixture
def run_id(site: Site) -> str:
    """The model of these tests is broken, so the run pauses at once: 1 "started", 2 "paused"."""
    asha = site.token("asha")
    run: str = httpx.post(f"{site.url}/v1/runs", headers=asha).json()["id"]
    for _ in range(100):
        if len(site.events(run)) == 2:
            return run
        time.sleep(0.05)
    pytest.fail("The run did not pause")


async def use(client: Client, tool: str, **arguments: Any) -> dict[str, Any]:
    result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    data: dict[str, Any] = result.structured_content
    return data


async def refusal(client: Client, tool: str, **arguments: Any) -> str:
    result = await client.call_tool(tool, arguments)
    assert result.is_error, result.structured_content
    text: str = result.content[0].text  # type: ignore[union-attr]
    return text


def person_does(site: Site, run_id: str, what: str, **body: Any) -> None:
    answer = httpx.post(f"{site.url}/v1/runs/{run_id}/{what}", json=body, headers=site.token("kabir"))
    assert answer.status_code == 200, answer.text


# --- What an AI tool can do ----------------------------------------------------------------------


@pytest.mark.parametrize("mode", [MODERN, "legacy"])
async def test_the_four_tools(site: Site, mode: str) -> None:
    async with site.connect("meera", mode) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
    assert list(tools) == ["find_suspects", "read_loan", "correct_field", "merge_duplicate"]
    for tool in tools.values():
        assert "run_id" in tool.input_schema["required"]  # nothing is remembered between two calls
        assert tool.output_schema
    assert [name for name, tool in tools.items() if tool.annotations and tool.annotations.read_only_hint] == [
        "find_suspects",
        "read_loan",
    ]


async def test_a_correction_reaches_the_room_and_can_be_rewound(site: Site, run_id: str) -> None:
    async with site.connect("asha", MODERN) as client:
        found = await use(client, "find_suspects", run_id=run_id, check="negative_balance")
        suspect = found["shown"][0]
        assert found["found"] >= len(found["shown"]) > 0
        assert suspect["loan"]["note"]
        loan_id, due = suspect["loan"]["loan_id"], suspect["amount_due_minor"]
        changed = await use(
            client,
            "correct_field",
            run_id=run_id,
            loan_id=loan_id,
            expected_version=suspect["version"],
            field="outstanding_minor",
            value=str(due + 1),
            reason=WHY,
        )
        assert changed["now"]["loan"]["outstanding_minor"] == due + 1
        assert changed["now"]["version"] == suspect["version"] + 1

        event = site.events(run_id)[-1]
        assert (event["seq"], event["type"], event["actor"]["name"]) == (changed["step"], "corrected", "Asha")
        assert (event["through"], event["reason"]) == ("mcp", WHY)

        person_does(
            site, run_id, "rewinds", to_seq=2, head_seq=3, resolutions=[{"loan_id": loan_id, "action": "restore"}]
        )
        assert (await use(client, "read_loan", run_id=run_id, loan_id=loan_id))["loan"] == suspect["loan"]


async def test_merging_a_duplicate(site: Site, run_id: str) -> None:
    async with site.connect("asha", MODERN) as client:
        keep, copy, *_ = (await use(client, "find_suspects", run_id=run_id, check="duplicates"))["shown"]
        ids = {"run_id": run_id, "keep_id": keep["loan"]["loan_id"], "duplicate_id": copy["loan"]["loan_id"]}
        merged = await use(client, "merge_duplicate", **ids, expected_version=1, reason=WHY)
        assert merged["now"]["loan"]["merged_into"] == keep["loan"]["loan_id"]
        again = await refusal(client, "merge_duplicate", **ids, expected_version=2, reason=WHY)
        assert "already merged" in again
        itself = ids | {"duplicate_id": ids["keep_id"]}
        assert "two different rows" in await refusal(
            client, "merge_duplicate", **itself, expected_version=1, reason=WHY
        )


async def test_two_merges_at_once_never_close_both_loans(site: Site, run_id: str) -> None:
    async with site.connect("asha", MODERN) as one, site.connect("kabir", MODERN) as two:
        shown = (await use(one, "find_suspects", run_id=run_id, check="duplicates"))["shown"]
        pairs = [(a["loan"]["loan_id"], b["loan"]["loan_id"]) for a, b in zip(shown[::2], shown[1::2], strict=True)]
        for a, b in pairs:
            call = {"run_id": run_id, "expected_version": 1, "reason": WHY}
            results = await asyncio.gather(
                one.call_tool("merge_duplicate", {**call, "keep_id": a, "duplicate_id": b}),
                two.call_tool("merge_duplicate", {**call, "keep_id": b, "duplicate_id": a}),
            )
            assert sorted(result.is_error for result in results) == [False, True]


# --- What it cannot do ---------------------------------------------------------------------------


async def test_a_person_who_was_faster_wins(site: Site, run_id: str) -> None:
    async with site.connect("asha", MODERN) as client:
        seen = await use(client, "read_loan", run_id=run_id, loan_id="LN-0001")
        patch = {"outstanding_minor": 7}
        person_does(site, run_id, "corrections", loan_id="LN-0001", expected_version=seen["version"], patch=patch)
        change = {"run_id": run_id, "loan_id": "LN-0001", "field": "outstanding_minor", "value": "8", "reason": WHY}
        refused = await refusal(client, "correct_field", **change, expected_version=seen["version"])
        assert "Kabir changed LN-0001 first. Read it again" in refused

        now = await use(client, "read_loan", run_id=run_id, loan_id="LN-0001")
        assert (now["loan"]["outstanding_minor"], now["edited_by_person"]) == (7, True)
        assert len(site.events(run_id)) == 3  # the refused call left nothing behind


async def test_a_viewer_can_look_but_not_change(site: Site, run_id: str) -> None:
    async with site.connect("meera", MODERN) as client:
        loan = await use(client, "read_loan", run_id=run_id, loan_id="LN-0001")
        same = {"run_id": run_id, "expected_version": loan["version"], "reason": WHY}
        assert "Only an Operator" in await refusal(
            client, "correct_field", **same, loan_id="LN-0001", field="currency", value="USD"
        )
        keep, copy, *_ = (await use(client, "find_suspects", run_id=run_id, check="duplicates"))["shown"]
        assert "Only an Operator" in await refusal(
            client, "merge_duplicate", **same, keep_id=keep["loan"]["loan_id"], duplicate_id=copy["loan"]["loan_id"]
        )
    assert len(site.events(run_id)) == 2


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"value": "a lot"}, "not a valid outstanding_minor"),
        ({"field": "currency", "value": "BTC"}, "not a valid currency"),
        ({"field": "borrower"}, "Input should be 'currency'"),
        ({"loan_id": "LN-9999"}, "no loan 'LN-9999'"),
        ({"run_id": str(uuid4())}, "no such run"),
        ({"run_id": "yesterday"}, "run_id"),
        ({"reason": ""}, "reason"),
    ],
)
async def test_calls_that_make_no_sense_say_why(site: Site, run_id: str, change: dict[str, str], message: str) -> None:
    good = {"run_id": run_id, "loan_id": "LN-0001", "field": "outstanding_minor", "value": "5", "reason": WHY}
    async with site.connect("asha", MODERN) as client:
        assert message in await refusal(client, "correct_field", **(good | change), expected_version=1)
    assert len(site.events(run_id)) == 2


async def test_too_many_calls(site: Site, run_id: str, monkeypatch: pytest.MonkeyPatch) -> None:
    small = our_mcp.RateLimit(2)
    allows = our_mcp.RateLimit.allows
    monkeypatch.setattr(our_mcp.RateLimit, "allows", lambda _, user_id: allows(small, user_id))
    async with site.connect("meera", MODERN) as client:
        for _ in range(2):
            await use(client, "read_loan", run_id=run_id, loan_id="LN-0001")
        assert "Too many calls" in await refusal(client, "read_loan", run_id=run_id, loan_id="LN-0001")
    async with site.connect("tomas", MODERN) as client:
        await use(client, "read_loan", run_id=run_id, loan_id="LN-0001")  # the limit is for each person


# --- The protocol, byte by byte ------------------------------------------------------------------


def call(site: Site, headers: dict[str, str], method: str = "tools/list", version: str = MODERN) -> httpx.Response:
    """One request that nothing came before: no handshake and no session."""
    prefix = "io.modelcontextprotocol/"
    meta = {
        f"{prefix}protocolVersion": MODERN,
        f"{prefix}clientCapabilities": {},
        f"{prefix}clientInfo": {"name": "test", "version": "1"},
    }
    return httpx.post(
        f"{site.url}/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": {"_meta": meta}},
        headers={
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": version,
            "Mcp-Method": method,
            **headers,
        },
    )


def test_one_request_is_enough(site: Site) -> None:
    answer = call(site, site.token("meera"))
    assert answer.status_code == 200, answer.text
    result = answer.json()["result"]
    assert (result["resultType"], result["cacheScope"], len(result["tools"])) == ("complete", "public", 4)
    assert "mcp-session-id" not in answer.headers

    discovered = call(site, site.token("meera"), "server/discover").json()["result"]
    assert MODERN in discovered["supportedVersions"]
    assert "run=" in json.dumps(discovered)  # tells the AI where a run_id comes from


@pytest.mark.parametrize("token", [None, "Bearer nonsense", "Basic YTpi"])
def test_nobody_gets_in_without_signing_in(site: Site, token: str | None) -> None:
    answer = call(site, {"Authorization": token} if token else {})
    assert (answer.status_code, answer.json()["code"]) == (401, "NOT_SIGNED_IN")
    assert answer.headers["www-authenticate"] == "Bearer"


def test_what_the_transport_refuses(site: Site) -> None:
    meera = site.token("meera")
    assert call(site, {**meera, "Origin": "https://evil.example"}).status_code == 403
    assert call(site, {**meera, "Origin": "http://localhost:5173"}).status_code == 200
    assert call(site, meera, version="2099-01-01").status_code == 400  # the header and the body disagree
    assert call(site, meera, "tools/forget").status_code == 404
    assert httpx.get(f"{site.url}/mcp", headers=meera).status_code == 405
    assert httpx.post(f"{site.url}/mcp", headers=meera, content=b"x" * 70_000).status_code == 413
