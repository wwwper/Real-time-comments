from sqlalchemy import func, select, text

from app.db import database
from app.db.schema import BOARD_ID, SENTIMENTS, boards, comments, likes, users
from app.services.session import public_user


def iso(timestamp):
    return timestamp.isoformat(timespec="microseconds")


def board_view(row):
    return {
        "boardId": row.id,
        "revision": row.revision,
        "layoutMode": row.layout_mode,
        "layoutVersion": row.layout_version,
        "updatedAt": iso(row.updated_at),
    }


def card_view(row, author, like_count=0, liked_by_me=False):
    return {
        "id": row.id,
        "author": author,
        "content": row.content,
        "x": row.x,
        "y": row.y,
        "sentiment": row.sentiment,
        "sentimentSource": row.sentiment_source,
        "sentimentVersion": row.sentiment_version,
        "contentVersion": row.content_version,
        "positionVersion": row.position_version,
        "createdAt": iso(row.created_at),
        "updatedAt": iso(row.updated_at),
        "likeCount": like_count,
        "likedByMe": liked_by_me,
    }


async def statistics(db):
    rows = await db.execute(
        select(comments.c.sentiment, func.count())
        .where(comments.c.board_id == BOARD_ID)
        .group_by(comments.c.sentiment)
    )
    counts = dict(rows.all())
    return {"total": sum(counts.values()), **{kind: counts.get(kind, 0) for kind in SENTIMENTS}}


async def snapshot(user_id):
    totals = (
        select(
            likes.c.comment_id,
            func.count().label("like_count"),
            func.bool_or(likes.c.user_id == user_id).label("liked"),
        )
        .group_by(likes.c.comment_id)
        .subquery()
    )
    async with database.begin() as db:
        await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        board = (await db.execute(select(boards).where(boards.c.id == BOARD_ID))).one()
        rows = await db.execute(
            select(comments, users.c.display_name, users.c.avatar_url, totals.c.like_count, totals.c.liked)
            .join(users, users.c.id == comments.c.author_id)
            .outerjoin(totals, totals.c.comment_id == comments.c.id)
            .where(comments.c.board_id == BOARD_ID)
            .order_by(comments.c.created_at, comments.c.id)
        )
        cards = [
            card_view(
                row,
                public_user(
                    {"id": row.author_id, "display_name": row.display_name, "avatar_url": row.avatar_url}
                ),
                row.like_count or 0,
                bool(row.liked),
            )
            for row in rows
        ]
        return {**board_view(board), "cards": cards, "stats": await statistics(db)}
