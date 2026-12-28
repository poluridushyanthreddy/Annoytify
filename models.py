from datetime import date, datetime

from sqlalchemy import (
    BigInteger, CheckConstraint, Date, DateTime, Identity, Index, String, func, text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    scheduled_for: Mapped[date] = mapped_column(Date, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ReminderDelivery(Base):
    __tablename__ = "reminder_deliveries"
    __table_args__ = (
        CheckConstraint("kind IN ('regular', 'final')", name="ck_reminder_kind"),
        CheckConstraint(
            "status IN ('pending', 'sent', 'rejected', 'uncertain')",
            name="ck_reminder_status",
        ),
        CheckConstraint(
            "(status = 'sent' AND sent_at IS NOT NULL AND telegram_message_id IS NOT NULL)"
            " OR (status <> 'sent' AND sent_at IS NULL AND telegram_message_id IS NULL)",
            name="ck_reminder_sent_details",
        ),
        Index("ix_reminder_deliveries_day_sent_at", "scheduled_for", "sent_at"),
        Index(
            "uq_reminder_deliveries_daily_final",
            "scheduled_for",
            unique=True,
            postgresql_where=text("kind = 'final' AND status <> 'rejected'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    scheduled_for: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(String(7), nullable=False)
    status: Mapped[str] = mapped_column(String(9), nullable=False)
    attempted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    telegram_message_id: Mapped[int | None] = mapped_column(BigInteger)
