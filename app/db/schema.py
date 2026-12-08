from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    func,
)

metadata = MetaData()
clock = func.clock_timestamp()
SENTIMENTS = ("positive", "neutral", "negative")
BOARD_ID = 1
MAX_X = 4096 - 248
MAX_Y = 4096 - 164
SCHEMA_REVISION = "0002"


users = Table(
    "users",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("username", String(64), nullable=False, unique=True),
    Column("display_name", String(64), nullable=False),
    Column("avatar_url", String(255)),
    Column("password_hash", Text, nullable=False),
)

sessions = Table(
    "sessions",
    metadata,
    Column("id_hash", String(64), primary_key=True),
    Column("user_id", ForeignKey("users.id"), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
    Column("revoked_at", DateTime(timezone=True)),
)

boards = Table(
    "boards",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("layout_mode", String(8), nullable=False, server_default="free"),
    Column("layout_version", BigInteger, nullable=False, server_default="0"),
    Column("revision", BigInteger, nullable=False, server_default="0"),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=clock),
    CheckConstraint("layout_mode IN ('free', 'grouped')", name="valid_layout"),
)

comments = Table(
    "comments",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("board_id", ForeignKey("boards.id"), nullable=False),
    Column("author_id", ForeignKey("users.id"), nullable=False),
    Column("content", Text, nullable=False),
    Column("x", Integer, nullable=False),
    Column("y", Integer, nullable=False),
    Column("sentiment", String(8), nullable=False),
    Column("sentiment_source", String(16), nullable=False),
    Column("sentiment_version", String(80), nullable=False),
    Column("content_version", BigInteger, nullable=False, server_default="1"),
    Column("position_version", BigInteger, nullable=False, server_default="1"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=clock),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=clock),
    CheckConstraint("char_length(content) BETWEEN 1 AND 500", name="valid_content"),
    CheckConstraint(f"x BETWEEN 0 AND {MAX_X} AND y BETWEEN 0 AND {MAX_Y}", name="valid_position"),
    CheckConstraint("sentiment IN ('positive', 'neutral', 'negative')", name="valid_sentiment"),
)
Index(
    "ix_comments_board_sentiment_order",
    comments.c.board_id,
    comments.c.sentiment,
    comments.c.created_at,
    comments.c.id,
)

likes = Table(
    "comment_likes",
    metadata,
    Column("comment_id", ForeignKey("comments.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", ForeignKey("users.id"), primary_key=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=clock),
)

events = Table(
    "board_events",
    metadata,
    Column("board_id", ForeignKey("boards.id"), primary_key=True),
    Column("revision", BigInteger, primary_key=True),
    Column("type", String(32), nullable=False),
    Column("payload", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=clock),
)

dedup = Table(
    "request_dedup",
    metadata,
    Column("user_id", ForeignKey("users.id"), primary_key=True),
    Column("request_id", String(80), primary_key=True),
    Column("request_hash", String(64), nullable=False),
    Column("result", JSON, nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
)
