"""Create reminder delivery log.

Revision ID: 70a8452b62d1
Revises: 2a0125785739
"""

from alembic import op
import sqlalchemy as sa

revision = "70a8452b62d1"
down_revision = "2a0125785739"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reminder_deliveries",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("scheduled_for", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(7), nullable=False),
        sa.Column("status", sa.String(9), nullable=False),
        sa.Column(
            "attempted_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("telegram_message_id", sa.BigInteger(), nullable=True),
        sa.CheckConstraint("kind IN ('regular', 'final')", name="ck_reminder_kind"),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'rejected', 'uncertain')",
            name="ck_reminder_status",
        ),
        sa.CheckConstraint(
            "(status = 'sent' AND sent_at IS NOT NULL AND telegram_message_id IS NOT NULL)"
            " OR (status <> 'sent' AND sent_at IS NULL AND telegram_message_id IS NULL)",
            name="ck_reminder_sent_details",
        ),
    )
    op.create_index(
        "ix_reminder_deliveries_day_sent_at",
        "reminder_deliveries",
        ["scheduled_for", "sent_at"],
    )
    op.create_index(
        "uq_reminder_deliveries_daily_final",
        "reminder_deliveries",
        ["scheduled_for"],
        unique=True,
        postgresql_where=sa.text("kind = 'final' AND status <> 'rejected'"),
    )


def downgrade() -> None:
    op.drop_table("reminder_deliveries")
