import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Request, Response

from app.config import settings
from app.db.board import snapshot
from app.errors import Problem
from app.schemas import ContentChange, Credentials, LayoutChange, LikeChange, NewCard, PositionChange
from app.services.board import write
from app.services.session import (
    COOKIE,
    Identity,
    RateLimit,
    authenticate,
    csrf,
    login,
    require_origin,
    revoke,
)

api = APIRouter(prefix="/api")
login_limit = RateLimit(60, 60)
account_limit = RateLimit(20, 60)
write_limit = RateLimit(180, 60)


async def identity(request: Request):
    return await authenticate(request.cookies.get(COOKIE))


async def writer(request: Request):
    require_origin(request)
    user = await identity(request)
    supplied = request.headers.get("x-csrf-token", "")
    if not supplied.isascii() or not hmac.compare_digest(supplied, user.csrf_token):
        raise Problem(403, "invalid_csrf", "安全令牌无效，请刷新后重试。")
    write_limit.check(user.user["id"])
    return user


Reader = Annotated[Identity, Depends(identity)]
Writer = Annotated[Identity, Depends(writer)]


@api.post("/session")
async def create_session(request: Request, response: Response, credentials: Credentials):
    require_origin(request)
    address = request.client.host if request.client else "unknown"
    login_limit.check(address)
    account_limit.check((address, credentials.username.casefold()))
    token, user, replaced = await login(
        credentials.username, credentials.password, request.cookies.get(COOKIE)
    )
    if replaced:
        request.app.state.room.revoke(replaced)
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        secure=settings.secure,
        samesite="lax",
        max_age=settings.session_hours * 3600,
    )
    return {"user": user, "csrfToken": csrf(token)}


@api.get("/session")
async def read_session(user: Reader):
    return {"user": user.user, "csrfToken": user.csrf_token}


@api.delete("/session", status_code=204)
async def delete_session(request: Request, response: Response, user: Writer):
    await revoke(user)
    request.app.state.room.revoke(user.session_id)
    response.delete_cookie(COOKIE, httponly=True, secure=settings.secure, samesite="lax")


@api.get("/board")
async def get_board(user: Reader):
    return await snapshot(user.user["id"])


Key = Annotated[str | None, Header(alias="Idempotency-Key")]
CardId = Annotated[int, Path(ge=1, le=2**53 - 1)]


async def write_to_board(request, user, key, operation, data, card_id=None):
    payload = data.model_dump() if data is not None else {}
    return await write(user, key, operation, card_id, payload, request.app.state.classify)


@api.post("/comments", status_code=201)
async def create_card(request: Request, data: NewCard, user: Writer, key: Key = None):
    return await write_to_board(request, user, key, "create", data)


@api.delete("/comments/{card_id}")
async def delete_card(card_id: CardId, request: Request, user: Writer, key: Key = None):
    return await write_to_board(request, user, key, "delete", None, card_id)


@api.patch("/comments/{card_id}/content")
async def edit_card(card_id: CardId, request: Request, data: ContentChange, user: Writer, key: Key = None):
    return await write_to_board(request, user, key, "content", data, card_id)


@api.patch("/comments/{card_id}/position")
async def move_card(card_id: CardId, request: Request, data: PositionChange, user: Writer, key: Key = None):
    return await write_to_board(request, user, key, "position", data, card_id)


@api.put("/comments/{card_id}/like")
async def like_card(card_id: CardId, request: Request, data: LikeChange, user: Writer, key: Key = None):
    return await write_to_board(request, user, key, "like", data, card_id)


@api.put("/board/layout")
async def set_layout(request: Request, data: LayoutChange, user: Writer, key: Key = None):
    return await write_to_board(request, user, key, "layout", data)
