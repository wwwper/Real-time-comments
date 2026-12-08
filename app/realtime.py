import asyncio
import logging
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from time import monotonic

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError

from app.db import database
from app.db.board import iso
from app.db.schema import BOARD_ID, boards, dedup, events, sessions
from app.errors import Problem
from app.services.session import COOKIE, Identity, authenticate, require_origin

log = logging.getLogger(__name__)


@dataclass(eq=False)
class Peer:
    identity: Identity
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=128))
    closed: asyncio.Event = field(default_factory=asyncio.Event)
    code: int = 1013


@dataclass
class Membership:
    identity: Identity
    peers: set[Peer] = field(default_factory=set)
    grace: asyncio.TimerHandle | None = None


class Room:
    def __init__(self):
        self.sessions: dict[str, Membership] = {}
        self.revision = 0
        self.recent_revocations: dict[str, float] = {}

    def people(self):
        people = {member.identity.user["id"]: member.identity.user for member in self.sessions.values()}
        return sorted(people.values(), key=lambda user: user["id"])

    def enqueue(self, peer, message):
        if peer.closed.is_set():
            return
        try:
            peer.queue.put_nowait(message)
        except asyncio.QueueFull:
            peer.closed.set()
            log.warning("slow_peer reason=queue_full")

    def fanout(self, message, actor=None, private_like=None):
        for member in self.sessions.values():
            for peer in member.peers:
                outgoing = message
                if actor is not None and member.identity.user["id"] == actor:
                    outgoing = {**message, "payload": {**message["payload"], "likedByMe": private_like}}
                self.enqueue(peer, outgoing)

    def presence(self):
        return {"type": "presence.changed", "users": self.people()}

    def log_connections(self):
        connections = sum(len(member.peers) for member in self.sessions.values())
        log.info("wall_connections=%s online_users=%s", connections, len(self.people()))

    def subscribe(self, peer):
        identity = peer.identity
        session_id = identity.session_id
        if self.recent_revocations.get(session_id, 0) > monotonic():
            return False
        if sum(len(member.peers) for member in self.sessions.values()) >= 256:
            return False
        member = self.sessions.get(session_id)
        if member and len(member.peers) >= 16:
            return False
        previous = self.people()
        if member is None:
            member = self.sessions[session_id] = Membership(identity)
        if member.grace:
            member.grace.cancel()
            member.grace = None
        member.peers.add(peer)
        self.enqueue(peer, {"type": "board.subscribed", "boardId": BOARD_ID})
        if self.people() == previous:
            self.enqueue(peer, self.presence())
        else:
            self.fanout(self.presence())
        self.log_connections()
        return True

    def disconnect(self, peer):
        session_id = peer.identity.session_id
        member = self.sessions.get(session_id)
        if member is None:
            return
        member.peers.discard(peer)
        if not member.peers and member.grace is None:
            delay = min(5, max(0, (member.identity.expires_at - datetime.now(UTC)).total_seconds()))
            member.grace = asyncio.get_running_loop().call_later(delay, self.remove, session_id)
        self.log_connections()

    def remove(self, session_id, code=1000):
        previous = self.people()
        member = self.sessions.pop(session_id, None)
        if member is None:
            return
        if member.grace:
            member.grace.cancel()
        for peer in member.peers:
            peer.code = code
            peer.closed.set()
        if self.people() != previous:
            self.fanout(self.presence())
        self.log_connections()

    def revoke(self, session_id):
        self.recent_revocations[session_id] = monotonic() + 30
        self.remove(session_id, code=4401)

    def publish(self, row):
        payload = dict(row.payload)
        actor = payload.pop("actorId", None)
        personal_like = payload.pop("likedByMe") if actor is not None else None
        self.fanout(
            {
                "boardId": BOARD_ID,
                "revision": row.revision,
                "type": row.type,
                "occurredAt": iso(row.created_at),
                "payload": payload,
            },
            actor=actor,
            private_like=personal_like,
        )
        self.revision = row.revision
        log.info(
            "wall_revision=%s dispatch_ms=%.1f",
            row.revision,
            (datetime.now(UTC) - row.created_at).total_seconds() * 1000,
        )

    async def dispatch(self):
        next_head = next_cleanup = monotonic()
        delay = 0.1
        while True:
            try:
                now = monotonic()
                async with database() as db:
                    if now >= next_head:
                        head = await db.scalar(select(boards.c.revision).where(boards.c.id == BOARD_ID))
                    rows = (
                        await db.execute(
                            select(events)
                            .where(events.c.board_id == BOARD_ID, events.c.revision > self.revision)
                            .order_by(events.c.revision)
                            .limit(128)
                        )
                    ).all()
                for row in rows:
                    self.publish(row)
                if now >= next_head:
                    self.fanout({"type": "board.head", "revision": head})
                    self.recent_revocations = {
                        key: expiry for key, expiry in self.recent_revocations.items() if expiry > now
                    }
                    next_head = now + 5
                if now >= next_cleanup:
                    await self.cleanup()
                    next_cleanup = now + 1800
                delay = 0.1
                if len(rows) == 128:
                    await asyncio.sleep(0)
                    continue
            except SQLAlchemyError as error:
                log.warning("dispatch_retry kind=%s retry_seconds=%s", type(error).__name__, delay)
                delay = min(2, delay * 2)
            await asyncio.sleep(delay)

    async def cleanup(self):
        now = datetime.now(UTC)
        async with database.begin() as db:
            await db.execute(
                delete(events).where(
                    events.c.board_id == BOARD_ID,
                    events.c.revision <= self.revision,
                    events.c.created_at < now - timedelta(hours=24),
                )
            )
            await db.execute(delete(dedup).where(dedup.c.expires_at < now))
            await db.execute(delete(sessions).where(sessions.c.expires_at < now))


async def send_messages(socket, peer):
    try:
        while True:
            message = await peer.queue.get()
            await asyncio.wait_for(socket.send_json(message), timeout=2)
    except TimeoutError:
        log.warning("slow_peer reason=send_timeout")
    except (OSError, RuntimeError, WebSocketDisconnect):
        pass


async def receive_disconnect(socket, peer):
    while True:
        message = await socket.receive()
        if message["type"] == "websocket.disconnect":
            return
        peer.code = 1008
        return


async def board_socket(socket: WebSocket):
    room = socket.app.state.room
    token = socket.cookies.get(COOKIE)
    try:
        require_origin(socket)
        identity = await authenticate(token)
    except (Problem, SQLAlchemyError):
        await socket.close(code=1008)
        return
    await socket.accept()
    peer = Peer(identity)
    if not room.subscribe(peer):
        code = 4401 if room.recent_revocations.get(identity.session_id, 0) > monotonic() else 1013
        await socket.close(code=code)
        return
    lifetime = max(0, (identity.expires_at - datetime.now(UTC)).total_seconds())
    tasks = [
        asyncio.create_task(send_messages(socket, peer)),
        asyncio.create_task(receive_disconnect(socket, peer)),
        asyncio.create_task(peer.closed.wait()),
    ]
    try:
        done, _ = await asyncio.wait(tasks, timeout=lifetime, return_when=asyncio.FIRST_COMPLETED)
        if not done:
            room.revoke(identity.session_id)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        room.disconnect(peer)
        with suppress(OSError, RuntimeError, TimeoutError, WebSocketDisconnect):
            if peer.code == 4401:
                await asyncio.wait_for(socket.send_json({"type": "session.expired"}), timeout=0.5)
            await asyncio.wait_for(socket.close(code=peer.code), timeout=0.5)
