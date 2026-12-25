"""Live rooms: who is watching a run, and how events reach them.

The rooms are held in memory, so there can be only one API process (docs/decisions.md, D19).
"""

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from rewindroom.ledger import Ledger
from rewindroom.models import Event, User

_INBOX_SIZE = 200


class Hello(BaseModel):
    """The first message of the browser. A browser cannot set headers on a WebSocket, and addresses end up in logs."""

    type: Literal["hello"]
    token: str
    after_seq: int = Field(ge=0, description="The newest event the browser already has.")


class EventMessage(BaseModel):
    type: Literal["event"] = "event"
    event: Event


class PresenceMessage(BaseModel):
    """Everybody in the room. It has no number, because only the newest one matters."""

    type: Literal["presence"] = "presence"
    people: list[User]


class Pong(BaseModel):
    type: Literal["pong"] = "pong"


RoomMessage = Annotated[EventMessage | PresenceMessage | Pong, Field(discriminator="type")]


class TooSlowError(Exception):
    """The browser did not read fast enough. It can come back and catch up."""


class Member:
    """One open page. A person with two tabs is two members."""

    def __init__(self, user: User) -> None:
        self.user = user
        self._inbox: asyncio.Queue[EventMessage | PresenceMessage | Pong] = asyncio.Queue(_INBOX_SIZE)
        self._too_slow = False

    def offer(self, message: EventMessage | PresenceMessage | Pong) -> None:
        """Never waits, so one slow browser cannot hold up the agent or the other people."""
        try:
            self._inbox.put_nowait(message)
        except asyncio.QueueFull:
            self._too_slow = True

    async def next(self) -> EventMessage | PresenceMessage | Pong:
        if self._too_slow:
            raise TooSlowError
        return await self._inbox.get()


class Hub:
    def __init__(self) -> None:
        self._rooms: defaultdict[UUID, list[Member]] = defaultdict(list)

    def join(self, run_id: UUID, user: User) -> Member:
        member = Member(user)
        self._rooms[run_id].append(member)
        self._tell_who_is_here(run_id)
        return member

    def leave(self, run_id: UUID, member: Member) -> None:
        self._rooms[run_id].remove(member)
        if self._rooms[run_id]:
            self._tell_who_is_here(run_id)
        else:
            del self._rooms[run_id]

    def publish(self, run_id: UUID, event: Event) -> None:
        for member in self._rooms.get(run_id, []):
            member.offer(EventMessage(event=event))

    def _tell_who_is_here(self, run_id: UUID) -> None:
        people = {member.user.id: member.user for member in self._rooms[run_id]}
        message = PresenceMessage(people=sorted(people.values(), key=lambda user: (user.role, user.name)))
        for member in self._rooms[run_id]:
            member.offer(message)


async def follow(
    ledger: Ledger, run_id: UUID, member: Member, after: int
) -> AsyncIterator[EventMessage | PresenceMessage | Pong]:
    """Every event after `after`, each once and in order, first from the log and then live.

    The member has to be in the room already. Reading the log first and joining second would lose
    whatever happens in between.
    """
    sent = after
    for event in await ledger.get_events(run_id, sent):
        yield EventMessage(event=event)
        sent = event.seq
    while True:
        message = await member.next()
        if not isinstance(message, EventMessage):
            yield message
        elif message.event.seq == sent + 1:
            yield message
            sent += 1
        elif message.event.seq > sent + 1:
            # Two writers finished close together and were announced in the wrong order. The log knows the right one.
            for event in await ledger.get_events(run_id, sent):
                yield EventMessage(event=event)
                sent = event.seq
