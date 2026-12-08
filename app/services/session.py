import hashlib
import hmac
import secrets
from collections import OrderedDict, deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from time import monotonic

from anyio import CapacityLimiter, to_thread
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import insert, select, update

from app.config import settings
from app.db import database
from app.db.schema import sessions, users
from app.errors import Problem

COOKIE = "wall_session"
hasher = PasswordHasher()
dummy_hash = hasher.hash(secrets.token_urlsafe(32))
password_slots = CapacityLimiter(4)


class RateLimit:
    def __init__(self, limit, seconds, max_keys=4096):
        self.limit = limit
        self.seconds = seconds
        self.max_keys = max_keys
        self.buckets = OrderedDict()

    def check(self, key):
        now = monotonic()
        while self.buckets and next(iter(self.buckets.values()))[-1] <= now - self.seconds:
            self.buckets.popitem(last=False)
        bucket = self.buckets.get(key)
        if bucket is None:
            if len(self.buckets) >= self.max_keys:
                raise Problem(429, "rate_limited", "请求过于频繁，请稍后重试。")
            bucket = self.buckets[key] = deque()
        while bucket and bucket[0] <= now - self.seconds:
            bucket.popleft()
        if len(bucket) >= self.limit:
            raise Problem(429, "rate_limited", "请求过于频繁，请稍后重试。")
        bucket.append(now)
        self.buckets.move_to_end(key)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def csrf(token):
    return hmac.new(token.encode(), b"wall:csrf:v1", hashlib.sha256).hexdigest()


def public_user(row):
    return {"id": row["id"], "displayName": row["display_name"], "avatarUrl": row["avatar_url"]}


@dataclass(frozen=True)
class Identity:
    session_id: str
    expires_at: datetime
    user: dict
    csrf_token: str


def unauthorized():
    return Problem(401, "unauthorized", "请登录后继续。")


async def authenticate(token):
    if not token or len(token) != 43:
        raise unauthorized()
    session_id = digest(token)
    async with database() as db:
        row = (
            (
                await db.execute(
                    select(users.c.id, users.c.display_name, users.c.avatar_url, sessions.c.expires_at)
                    .join(sessions, sessions.c.user_id == users.c.id)
                    .where(
                        sessions.c.id_hash == session_id,
                        sessions.c.revoked_at.is_(None),
                        sessions.c.expires_at > datetime.now(UTC),
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
    if row is None:
        raise unauthorized()
    return Identity(session_id, row.expires_at, public_user(row), csrf(token))


async def login(username, password, previous_token=None):
    async with database() as db:
        row = (await db.execute(select(users).where(users.c.username == username))).mappings().one_or_none()
    try:
        await to_thread.run_sync(
            hasher.verify, row.password_hash if row else dummy_hash, password, limiter=password_slots
        )
    except VerifyMismatchError:
        raise Problem(401, "invalid_credentials", "账号或密码不正确。") from None
    if row is None:
        raise Problem(401, "invalid_credentials", "账号或密码不正确。")
    token = secrets.token_urlsafe(32)
    replaced = None
    async with database.begin() as db:
        if previous_token and len(previous_token) == 43:
            replaced = await db.scalar(
                update(sessions)
                .where(sessions.c.id_hash == digest(previous_token), sessions.c.revoked_at.is_(None))
                .values(revoked_at=datetime.now(UTC))
                .returning(sessions.c.id_hash)
            )
        await db.execute(
            insert(sessions).values(
                id_hash=digest(token),
                user_id=row.id,
                expires_at=datetime.now(UTC) + timedelta(hours=settings.session_hours),
            )
        )
    return token, public_user(row), replaced


async def revoke(identity):
    async with database.begin() as db:
        await db.execute(
            update(sessions)
            .where(sessions.c.id_hash == identity.session_id)
            .values(revoked_at=datetime.now(UTC))
        )


def require_origin(connection):
    if connection.headers.get("origin") != settings.origin:
        raise Problem(403, "invalid_origin", "请求来源无效。")
