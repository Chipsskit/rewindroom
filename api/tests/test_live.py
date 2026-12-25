"""Live rooms: joining, catching up, order, and who may come in."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from rewindroom import routes
from rewindroom.ledger import Ledger
from rewindroom.live import EventMessage, Hub, Member, PresenceMessage, TooSlowError, follow
from rewindroom.models import Event
from tests.room import Room
from tests.test_api import Headers, asha, correction, meera, run  # noqa: F401 (fixtures)


async def take(stream: AsyncIterator[Any], count: int) -> list[int]:
    """The numbers of the next events. Presence is skipped."""
    seen: list[int] = []
    async with asyncio.timeout(5):
        while len(seen) < count:
            message = await anext(stream)
            if isinstance(message, EventMessage):
                seen.append(message.event.seq)
    return seen


@pytest.fixture
def hub(room: Room) -> Hub:
    hub = Hub()
    room.ledger._publish = hub.publish
    return hub


async def test_events_arrive_live_in_order(room: Room, hub: Hub) -> None:
    stream = follow(room.ledger, room.run_id, hub.join(room.run_id, room.asha), 0)
    assert await take(stream, 1) == [1]
    await room.person("LN-0001", outstanding_minor=1)
    await room.agent("LN-0002", outstanding_minor=2)
    assert await take(stream, 2) == [2, 3]


async def test_coming_back_gives_only_what_was_missed(room: Room, hub: Hub) -> None:
    for amount in (1, 2, 3):
        await room.person("LN-0001", outstanding_minor=amount)
    stream = follow(room.ledger, room.run_id, hub.join(room.run_id, room.asha), 2)
    assert await take(stream, 2) == [3, 4]


async def test_what_happens_while_catching_up_arrives_once(room: Room, hub: Hub) -> None:
    class BusyLedger(Ledger):
        """Somebody writes after the log was read and before the first message went out."""

        async def get_events(self, run_id: UUID, after: int = 0) -> list[Event]:
            events = await super().get_events(run_id, after)
            if after == 0:
                await room.person("LN-0001", outstanding_minor=1)
            return events

    member = hub.join(room.run_id, room.asha)
    await room.person("LN-0002", outstanding_minor=5)  # both in the log and in the inbox
    stream = follow(BusyLedger(room.pool), room.run_id, member, 0)
    assert await take(stream, 3) == [1, 2, 3]
    await room.person("LN-0003", outstanding_minor=5)
    assert await take(stream, 1) == [4]


async def test_a_wrong_order_of_announcements_is_repaired(room: Room) -> None:
    hub, late = Hub(), list[Event]()
    room.ledger._publish = lambda run_id, event: late.append(event)
    stream = follow(room.ledger, room.run_id, hub.join(room.run_id, room.asha), 0)
    assert await take(stream, 1) == [1]  # the log is read now, so the rest can only come from the announcements
    await room.person("LN-0001", outstanding_minor=1)
    await room.person("LN-0001", outstanding_minor=2)
    for event in reversed(late):
        hub.publish(room.run_id, event)
    assert await take(stream, 2) == [2, 3]
    await room.person("LN-0001", outstanding_minor=3)
    hub.publish(room.run_id, late[-1])
    assert await take(stream, 1) == [4]


async def test_a_refused_write_is_not_announced(room: Room) -> None:
    published: list[Event] = []
    room.ledger._publish = lambda run_id, event: published.append(event)
    await room.person("LN-0001", outstanding_minor=1)
    with pytest.raises(Exception, match="already has these values"):
        await room.person("LN-0001", outstanding_minor=1)
    assert [event.seq for event in published] == [2]


async def test_a_slow_reader_is_dropped_and_nobody_waits(room: Room) -> None:
    [event] = await room.ledger.get_events(room.run_id)
    hub = Hub()
    slow = hub.join(room.run_id, room.asha)
    for _ in range(500):
        hub.publish(room.run_id, event)
    with pytest.raises(TooSlowError):
        await slow.next()


async def test_presence_counts_people_and_not_tabs(room: Room) -> None:
    hub = Hub()

    async def newest(member: Member) -> list[str]:
        message: Any = None
        while not member._inbox.empty():
            message = await member.next()
        assert isinstance(message, PresenceMessage)
        return [user.name for user in message.people]

    asha_tab = hub.join(room.run_id, room.asha)
    second_tab = hub.join(room.run_id, room.asha)
    kabir_tab = hub.join(room.run_id, room.kabir)
    hub.join(uuid4(), room.kabir)  # another room
    assert await newest(asha_tab) == ["Asha", "Kabir"]
    hub.leave(room.run_id, second_tab)
    assert await newest(kabir_tab) == ["Asha", "Kabir"]
    hub.leave(room.run_id, asha_tab)
    assert await newest(kabir_tab) == ["Kabir"]


# --- Over a real WebSocket -----------------------------------------------------------------------


def hello(headers: Headers, after: int = 0) -> str:
    token = headers["Authorization"].removeprefix("Bearer ")
    return json.dumps({"type": "hello", "token": token, "after_seq": after})


def receive_until(socket: WebSocketTestSession, kind: str) -> Any:
    while (message := socket.receive_json())["type"] != kind:
        pass
    return message


def test_two_people_in_one_room(client: TestClient, asha: Headers, meera: Headers, run: str) -> None:  # noqa: F811
    with client.websocket_connect(f"{run}/ws") as operator, client.websocket_connect(f"{run}/ws") as viewer:
        operator.send_text(hello(asha, after=2))
        assert [p["name"] for p in receive_until(operator, "presence")["people"]] == ["Asha"]
        viewer.send_text(hello(meera, after=2))
        assert [p["role"] for p in receive_until(viewer, "presence")["people"]] == ["operator", "viewer"]

        client.post(f"{run}/corrections", json=correction(), headers=asha)
        for socket in (operator, viewer):
            event = receive_until(socket, "event")["event"]
            assert (event["seq"], event["type"], event["actor"]["name"]) == (3, "corrected", "Asha")
        viewer.send_text('{"type": "ping"}')
        assert receive_until(viewer, "pong")


@pytest.mark.parametrize("first", ["no json", '{"type": "ping"}', '{"type": "hello", "token": "x", "after_seq": 0}'])
def test_without_a_valid_hello_the_door_stays_closed(client: TestClient, run: str, first: str) -> None:  # noqa: F811
    with client.websocket_connect(f"{run}/ws") as socket:
        socket.send_text(first)
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
    assert closed.value.code == 4401


def test_silence_closes_the_socket(client: TestClient, run: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(routes, "HELLO_WITHIN_SECONDS", 0.05)
    with client.websocket_connect(f"{run}/ws") as socket, pytest.raises(WebSocketDisconnect) as closed:
        socket.receive_json()
    assert closed.value.code == 4401


def test_a_room_that_does_not_exist(client: TestClient, asha: Headers) -> None:  # noqa: F811
    with client.websocket_connect(f"/v1/runs/{uuid4()}/ws") as socket:
        socket.send_text(hello(asha))
        with pytest.raises(WebSocketDisconnect) as closed:
            receive_until(socket, "event")
    assert closed.value.code == 4404
