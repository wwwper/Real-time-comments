"""Create the persistent wall, accounts, and event store."""

from alembic import op

revision = "0001"
down_revision = None


def upgrade():
    op.execute("""CREATE TABLE boards (
    id SERIAL NOT NULL,
    layout_mode VARCHAR(8) DEFAULT 'free' NOT NULL,
    layout_version BIGINT DEFAULT '0' NOT NULL,
    revision BIGINT DEFAULT '0' NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT valid_layout CHECK (layout_mode IN ('free', 'grouped'))
)""")
    op.execute("""CREATE TABLE users (
    id SERIAL NOT NULL,
    username VARCHAR(64) NOT NULL,
    display_name VARCHAR(64) NOT NULL,
    avatar_url VARCHAR(255),
    password_hash TEXT NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (username)
)""")
    op.execute("""CREATE TABLE board_events (
    board_id INTEGER NOT NULL,
    revision BIGINT NOT NULL,
    type VARCHAR(32) NOT NULL,
    payload JSON NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
    PRIMARY KEY (board_id, revision),
    FOREIGN KEY(board_id) REFERENCES boards (id)
)""")
    op.execute("""CREATE TABLE comments (
    id BIGSERIAL NOT NULL,
    board_id INTEGER NOT NULL,
    author_id INTEGER NOT NULL,
    content TEXT NOT NULL,
    x INTEGER NOT NULL,
    y INTEGER NOT NULL,
    sentiment VARCHAR(8) NOT NULL,
    sentiment_source VARCHAR(16) NOT NULL,
    sentiment_version VARCHAR(80) NOT NULL,
    content_version BIGINT DEFAULT '1' NOT NULL,
    position_version BIGINT DEFAULT '1' NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT valid_content CHECK (char_length(content) BETWEEN 1 AND 500),
    CONSTRAINT valid_position CHECK (x BETWEEN 0 AND 3848 AND y BETWEEN 0 AND 3932),
    CONSTRAINT valid_sentiment CHECK (sentiment IN ('positive', 'neutral', 'negative')),
    FOREIGN KEY(board_id) REFERENCES boards (id),
    FOREIGN KEY(author_id) REFERENCES users (id)
)""")
    op.execute("""CREATE TABLE request_dedup (
    user_id INTEGER NOT NULL,
    request_id VARCHAR(80) NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    result JSON NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (user_id, request_id),
    FOREIGN KEY(user_id) REFERENCES users (id)
)""")
    op.execute("""CREATE TABLE sessions (
    id_hash VARCHAR(64) NOT NULL,
    user_id INTEGER NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    revoked_at TIMESTAMP WITH TIME ZONE,
    PRIMARY KEY (id_hash),
    FOREIGN KEY(user_id) REFERENCES users (id)
)""")
    op.execute("""CREATE TABLE comment_likes (
    comment_id BIGINT NOT NULL,
    user_id INTEGER NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
    PRIMARY KEY (comment_id, user_id),
    FOREIGN KEY(comment_id) REFERENCES comments (id),
    FOREIGN KEY(user_id) REFERENCES users (id)
)""")
    op.execute(
        """CREATE INDEX ix_comments_board_sentiment_order ON comments (board_id, sentiment, created_at, id)"""
    )
    op.execute("""CREATE INDEX ix_request_dedup_expires_at ON request_dedup (expires_at)""")
    op.execute("""CREATE INDEX ix_sessions_expires_at ON sessions (expires_at)""")
    op.execute("""INSERT INTO boards (id) VALUES (1)""")


def downgrade():
    op.execute("""DROP TABLE comment_likes""")
    op.execute("""DROP TABLE sessions""")
    op.execute("""DROP TABLE request_dedup""")
    op.execute("""DROP TABLE comments""")
    op.execute("""DROP TABLE board_events""")
    op.execute("""DROP TABLE users""")
    op.execute("""DROP TABLE boards""")
