import argparse
import os
import time as clock
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from database import get_engine
from models import ReminderDelivery, Task
from reminder_rule import decide_reminder
from task_estimator import estimate_task_minutes
from telegram_client import (
    TelegramDeliveryUncertain,
    TelegramRejectedError,
    send_telegram_message,
)


@dataclass
class DryRunState:
    day: date | None = None
    last_reminder_at: datetime | None = None
    final_reminder_sent: bool = False


def print_dry_run(message: str) -> None:
    print(message, flush=True)


def build_reminder(
    session: Session,
    *,
    now: datetime,
    quiet_start: time,
    quiet_end: time,
    last_reminder_at: datetime | None,
    final_reminder_sent: bool,
) -> tuple[Literal["regular", "final"], str] | None:
    if now.utcoffset() is None:
        raise ValueError("The worker clock must include a timezone")
    day = now.date()
    rows = session.execute(
        select(Task.title, Task.created_at)
        .where(
            Task.scheduled_for == day,
            Task.completed_at.is_(None),
            Task.created_at <= now,
        )
        .order_by(Task.id)
    ).all()
    if not rows:
        return None

    titles = [row.title for row in rows]
    # Approximate the start of pending work from the oldest remaining task.
    awake_since = time.min
    if quiet_start > quiet_end or now.time() >= quiet_end:
        awake_since = quiet_end
    waking_start = datetime.combine(day, awake_since, now.tzinfo)
    pending_since = max(
        waking_start.astimezone(timezone.utc), min(row.created_at for row in rows)
    )
    decision = decide_reminder(
        now=now,
        pending_titles=titles,
        quiet_start=quiet_start,
        quiet_end=quiet_end,
        pending_since=pending_since,
        last_reminder_at=last_reminder_at,
        final_reminder_sent=final_reminder_sent,
    )
    if decision == "wait":
        return None

    lines = [f"{len(titles)} pending task(s) for {day}"]
    lines.extend(f"- {title}" for title in titles)
    minimum = maximum = unknown = 0
    for title in titles:
        estimate = estimate_task_minutes(title)
        if estimate is None:
            unknown += 1
        else:
            minimum += estimate[0]
            maximum += estimate[1]
    if unknown < len(titles):
        lines.append(f"Estimated work: {minimum}-{maximum} minutes")
    if unknown:
        lines.append(f"Unknown duration: {unknown} task(s)")
    return decision, "\n".join(lines)


def run_tick(
    session: Session,
    *,
    now: datetime,
    quiet_start: time,
    quiet_end: time,
    state: DryRunState,
    sender: Callable[[str], None] = print_dry_run,
) -> str | None:
    """Check whether a reminder is due and emit a dry-run preview."""
    if now.utcoffset() is None:
        raise ValueError("The worker clock must include a timezone")

    day = now.date()
    if state.day != day:
        state.day = day
        state.last_reminder_at = None
        state.final_reminder_sent = False

    reminder = build_reminder(
        session, now=now, quiet_start=quiet_start, quiet_end=quiet_end,
        last_reminder_at=state.last_reminder_at,
        final_reminder_sent=state.final_reminder_sent,
    )
    if reminder is None:
        return None
    kind, message = reminder
    message = f"[DRY RUN | {kind}] {message}"
    sender(message)
    state.last_reminder_at = now
    if kind == "final":
        state.final_reminder_sent = True
    return message


def run_live_tick(
    session: Session,
    *,
    now: datetime,
    quiet_start: time,
    quiet_end: time,
    sender: Callable[[str], int],
) -> str | None:
    """Commit a reservation before sending and record its outcome separately."""
    day = now.date()
    with session.begin():
        # Serialize reservation decisions for this planner day across workers.
        lock = func.pg_try_advisory_xact_lock(426831, day.toordinal())
        if not session.scalar(select(lock)):
            return None

        same_day = ReminderDelivery.scheduled_for == day
        last_attempt = session.scalar(
            select(ReminderDelivery)
            .where(same_day)
            .order_by(ReminderDelivery.attempted_at.desc(), ReminderDelivery.id.desc())
            .limit(1)
        )
        last_activity = None
        if last_attempt is not None:
            last_activity = last_attempt.attempted_at
            if last_attempt.sent_at is not None:
                last_activity = max(last_activity, last_attempt.sent_at)
        final_reserved = session.scalar(
            select(ReminderDelivery.id)
            .where(
                same_day,
                ReminderDelivery.kind == "final",
                ReminderDelivery.status != "rejected",
            )
            .limit(1)
        ) is not None
        reminder = build_reminder(
            session, now=now, quiet_start=quiet_start, quiet_end=quiet_end,
            last_reminder_at=last_activity, final_reminder_sent=final_reserved,
        )
        if reminder is None:
            return None

        kind, message = reminder
        delivery = ReminderDelivery(
            scheduled_for=day, kind=kind, status="pending", attempted_at=now
        )
        session.add(delivery)
        session.flush()
        delivery_id = delivery.id

    message_id = None
    try:
        message_id = sender(message)
    except TelegramRejectedError:
        outcome = "rejected"
    except TelegramDeliveryUncertain:
        outcome = "uncertain"
    else:
        outcome = "sent"

    with session.begin():
        delivery = session.get(ReminderDelivery, delivery_id)
        delivery.status = outcome
        if message_id is not None:
            delivery.telegram_message_id = message_id
            delivery.sent_at = datetime.now(timezone.utc)
    return outcome


def main() -> None:
    parser = argparse.ArgumentParser(description="Preview or send Annoytify reminders")
    parser.add_argument("--timezone", required=True, type=ZoneInfo, help="IANA timezone")
    parser.add_argument("--quiet-start", type=time.fromisoformat, default=time(23))
    parser.add_argument("--quiet-end", type=time.fromisoformat, default=time(7))
    parser.add_argument("--once", action="store_true", help="Check once and exit")
    parser.add_argument("--send", action="store_true", help="Send real Telegram messages")
    args = parser.parse_args()
    if args.quiet_start == args.quiet_end or any(
        boundary.tzinfo is not None for boundary in (args.quiet_start, args.quiet_end)
    ):
        parser.error("Quiet hours must be distinct local clock times")

    live_sender = None
    if args.send:
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        if not token:
            parser.error("--send requires TELEGRAM_BOT_TOKEN")
        try:
            chat_id = int(os.environ.get("TELEGRAM_CHAT_ID", ""))
        except ValueError:
            parser.error("--send requires a numeric TELEGRAM_CHAT_ID")

        def live_sender(message: str) -> int:
            return send_telegram_message(token, chat_id, message)

    state = DryRunState()
    engine = get_engine()
    try:
        while True:
            try:
                with Session(engine) as session:
                    now = datetime.now(args.timezone)
                    if live_sender is None:
                        result = run_tick(
                            session, now=now, quiet_start=args.quiet_start,
                            quiet_end=args.quiet_end, state=state,
                        )
                    else:
                        result = run_live_tick(
                            session, now=now, quiet_start=args.quiet_start,
                            quiet_end=args.quiet_end, sender=live_sender,
                        )
            except OperationalError:
                if args.once:
                    raise SystemExit("PostgreSQL reminder check failed")
                print("PostgreSQL reminder check failed. Retrying in 60 seconds.", flush=True)
            else:
                if live_sender is not None and result is not None:
                    print(f"Telegram delivery: {result}", flush=True)
                elif result is None and args.once:
                    print("No reminder due.", flush=True)

            if args.once:
                return
            clock.sleep(60)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
