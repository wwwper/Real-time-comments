import hashlib
import json
import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db import database
from app.db.board import card_view, iso, statistics
from app.db.schema import BOARD_ID, boards, clock, comments, dedup, events, likes, sessions
from app.errors import Problem
from app.services.session import unauthorized

KEY = re.compile(r"[A-Za-z0-9_-]{8,80}")


async def deduplicated(db, user_id, key, fingerprint):
    record = (
        await db.execute(
            select(dedup).where(
                dedup.c.user_id == user_id, dedup.c.request_id == key, dedup.c.expires_at > clock
            )
        )
    ).one_or_none()
    if record is None:
        return None
    if record.request_hash != fingerprint:
        raise Problem(409, "idempotency_conflict", "请求标识已用于另一项操作。")
    return record.result


async def get_card(db, card_id, user_id, operation):
    card = (
        await db.execute(select(comments).where(comments.c.id == card_id, comments.c.board_id == BOARD_ID))
    ).one_or_none()
    if card is None:
        raise Problem(404, "card_missing", "找不到这张便签。")
    permitted = card.author_id != user_id if operation == "like" else card.author_id == user_id
    if not permitted:
        raise Problem(403, "card_forbidden", "你没有权限执行此操作。")
    return card


def check_version(expected, actual, details):
    if expected != actual:
        raise Problem(409, "stale_version", "便签或布局已更新，请核对最新状态后重试。", details)


def check_content_version(card, data):
    check_version(
        data["expectedContentVersion"],
        card.content_version,
        {"contentVersion": card.content_version, "content": card.content},
    )


async def classify_pending(db, user_id, operation, card_id, data):
    if operation == "content":
        card = await get_card(db, card_id, user_id, operation)
        check_content_version(card, data)
        return card.content != data["content"]
    return operation == "create"


async def change(db, board, identity, operation, card_id, data, classification):
    user_id = identity.user["id"]
    if operation == "create":
        row = (
            await db.execute(
                insert(comments)
                .values(board_id=BOARD_ID, author_id=user_id, **data, **classification)
                .returning(comments)
            )
        ).one()
        return "card.created", {"card": card_view(row, identity.user), "stats": await statistics(db)}

    if operation == "layout":
        payload = {"mode": board.layout_mode, "layoutVersion": board.layout_version}
        if data["mode"] == board.layout_mode:
            return None, payload
        check_version(data["expectedLayoutVersion"], board.layout_version, payload)
        payload = {"mode": data["mode"], "layoutVersion": board.layout_version + 1}
        await db.execute(
            update(boards)
            .where(boards.c.id == BOARD_ID)
            .values(layout_mode=payload["mode"], layout_version=payload["layoutVersion"])
        )
        return "board.layout.changed", payload

    card = await get_card(db, card_id, user_id, operation)
    if operation == "delete":
        await db.execute(delete(comments).where(comments.c.id == card.id))
        return "card.deleted", {"cardId": card.id, "stats": await statistics(db)}

    if operation == "content":
        check_content_version(card, data)
        if data["content"] == card.content:
            return None, {"cardId": card_id, "contentVersion": card.content_version}
        version = card.content_version + 1
        changed_at = await db.scalar(
            update(comments)
            .where(comments.c.id == card_id)
            .values(content=data["content"], content_version=version, updated_at=clock, **classification)
            .returning(comments.c.updated_at)
        )
        return "card.content.changed", {
            "cardId": card_id,
            "content": data["content"],
            "contentVersion": version,
            "sentiment": classification["sentiment"],
            "sentimentSource": classification["sentiment_source"],
            "sentimentVersion": classification["sentiment_version"],
            "updatedAt": iso(changed_at),
            "stats": await statistics(db),
        }

    if operation == "position":
        position = {"cardId": card_id, "x": card.x, "y": card.y, "positionVersion": card.position_version}
        if board.layout_mode != "free":
            raise Problem(409, "grouped_layout", "请先恢复自由布局再拖动。", position)
        check_version(data["expectedPositionVersion"], card.position_version, position)
        if (card.x, card.y) == (data["x"], data["y"]):
            return None, position
        version = card.position_version + 1
        changed_at = await db.scalar(
            update(comments)
            .where(comments.c.id == card_id)
            .values(x=data["x"], y=data["y"], position_version=version, updated_at=clock)
            .returning(comments.c.updated_at)
        )
        return "card.position.changed", {
            "cardId": card_id,
            "x": data["x"],
            "y": data["y"],
            "positionVersion": version,
            "updatedAt": iso(changed_at),
        }

    if data["liked"]:
        command = pg_insert(likes).values(comment_id=card_id, user_id=user_id).on_conflict_do_nothing()
    else:
        command = delete(likes).where(likes.c.comment_id == card_id, likes.c.user_id == user_id)
    changed = await db.scalar(command.returning(likes.c.user_id))
    total = await db.scalar(select(func.count()).select_from(likes).where(likes.c.comment_id == card_id))
    return ("card.like.changed" if changed is not None else None), {
        "cardId": card_id,
        "likeCount": total,
        "likedByMe": data["liked"],
    }


async def write(identity, key, operation, card_id, data, classifier):
    if not key or not KEY.fullmatch(key):
        raise Problem(400, "invalid_idempotency_key", "缺少有效的 Idempotency-Key。")
    user_id = identity.user["id"]
    normalized = json.dumps([operation, card_id, data], sort_keys=True).encode()
    fingerprint = hashlib.sha256(normalized).hexdigest()

    async with database.begin() as db:
        await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        previous = await deduplicated(db, user_id, key, fingerprint)
        if previous is not None:
            return previous
        needs_classification = await classify_pending(db, user_id, operation, card_id, data)
    classification = await classifier(data["content"]) if needs_classification else None

    async with database.begin() as db:
        board = (await db.execute(select(boards).where(boards.c.id == BOARD_ID).with_for_update())).one()
        valid = await db.scalar(
            select(sessions.c.id_hash)
            .where(
                sessions.c.id_hash == identity.session_id,
                sessions.c.revoked_at.is_(None),
                sessions.c.expires_at > clock,
            )
            .with_for_update(read=True)
        )
        if valid is None:
            raise unauthorized()
        previous = await deduplicated(db, user_id, key, fingerprint)
        if previous is not None:
            return previous
        event_type, payload = await change(db, board, identity, operation, card_id, data, classification)
        revision = board.revision
        if event_type:
            revision += 1
            occurred_at = await db.scalar(
                update(boards)
                .where(boards.c.id == BOARD_ID)
                .values(revision=revision, updated_at=clock)
                .returning(boards.c.updated_at)
            )
            event_payload = payload
            if operation == "like":
                event_payload = {**payload, "actorId": user_id}
            await db.execute(
                insert(events).values(
                    board_id=BOARD_ID,
                    revision=revision,
                    type=event_type,
                    payload=event_payload,
                    created_at=occurred_at,
                )
            )
        result = {"revision": revision, **payload}
        record = pg_insert(dedup).values(
            user_id=user_id,
            request_id=key,
            request_hash=fingerprint,
            result=result,
            expires_at=datetime.now(UTC) + timedelta(hours=24),
        )
        await db.execute(
            record.on_conflict_do_update(
                index_elements=[dedup.c.user_id, dedup.c.request_id],
                set_={
                    name: getattr(record.excluded, name) for name in ("request_hash", "result", "expires_at")
                },
            )
        )
    return result
