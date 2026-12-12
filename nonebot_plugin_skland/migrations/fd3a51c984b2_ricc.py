"""RICC posts, delivery outbox and activation state."""

import sqlalchemy as sa
from alembic import op

revision = "fd3a51c984b2"
down_revision = "6f2c3a9b8d71"
branch_labels = None
depends_on = None


def upgrade(name: str = "") -> None:
    if name:
        return
    op.create_table(
        "skland_ricc_state",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("identity", sa.String(64), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("renewed", sa.Boolean(), nullable=False),
        sa.Column("tested", sa.String(32), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("groups", sa.Text(), nullable=False),
        sa.Column("synced", sa.BigInteger(), nullable=False),
        sa.Column("alerts", sa.Text(), nullable=False),
    )
    op.create_table(
        "skland_ricc_post",
        sa.Column("post_id", sa.String(128), primary_key=True),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("seen", sa.BigInteger(), nullable=False),
    )
    op.create_table(
        "skland_ricc_delivery",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("group_id", sa.String(32), nullable=False, index=True),
        sa.Column("post_id", sa.String(128), sa.ForeignKey("skland_ricc_post.post_id"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, index=True),
        sa.Column("part", sa.String(8), nullable=False),
        sa.Column("card_at", sa.BigInteger(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("due", sa.BigInteger(), nullable=False),
        sa.Column("updated", sa.BigInteger(), nullable=False),
        sa.UniqueConstraint("group_id", "post_id", name="uq_ricc_group_post"),
    )


def downgrade(name: str = "") -> None:
    if name:
        return
    op.drop_table("skland_ricc_delivery")
    op.drop_table("skland_ricc_post")
    op.drop_table("skland_ricc_state")
