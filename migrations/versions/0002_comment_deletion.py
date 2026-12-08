"""Remove associated likes when a comment is deleted."""

from alembic import op

revision = "0002"
down_revision = "0001"

CONSTRAINT = "comment_likes_comment_id_fkey"


def upgrade():
    op.drop_constraint(CONSTRAINT, "comment_likes", type_="foreignkey")
    op.create_foreign_key(CONSTRAINT, "comment_likes", "comments", ["comment_id"], ["id"], ondelete="CASCADE")


def downgrade():
    op.drop_constraint(CONSTRAINT, "comment_likes", type_="foreignkey")
    op.create_foreign_key(CONSTRAINT, "comment_likes", "comments", ["comment_id"], ["id"])
