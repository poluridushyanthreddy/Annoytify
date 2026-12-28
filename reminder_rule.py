from collections.abc import Sequence
from datetime import datetime, time, timedelta, timezone
from typing import Literal

from task_estimator import estimate_task_minutes


def decide_reminder(
    *,
    now: datetime,
    pending_titles: Sequence[str],
    quiet_start: time,
    quiet_end: time,
    pending_since: datetime,
    last_reminder_at: datetime | None = None,
    final_reminder_sent: bool = False,
) -> Literal["regular", "final", "wait"]:
    """Decide for today's pending tasks using the planner's local clock.

    Pass now in the planner's timezone, and quiet hours as local clock times.
    pending_since is when the day first had pending work during waking hours.
    Pass only successful sends when supplying reminder history.
    """
    if quiet_start == quiet_end:
        raise ValueError("Quiet hours must have distinct start and end times")
    if any(
        instant is not None and instant.utcoffset() is None
        for instant in (now, pending_since, last_reminder_at)
    ):
        raise ValueError("Reminder timestamps must include a timezone")

    local_time = now.time()
    if quiet_start < quiet_end:
        in_quiet_hours = quiet_start <= local_time < quiet_end
    else:
        in_quiet_hours = local_time >= quiet_start or local_time < quiet_end

    if not pending_titles or in_quiet_hours:
        return "wait"

    next_quiet_day = now.date()
    if local_time >= quiet_start:
        next_quiet_day += timedelta(days=1)
    next_quiet_start = datetime.combine(next_quiet_day, quiet_start, now.tzinfo)
    now_utc = now.astimezone(timezone.utc)
    time_left = next_quiet_start.astimezone(timezone.utc) - now_utc
    minimum_interval = timedelta(minutes=30)

    if time_left <= minimum_interval:
        if final_reminder_sent:
            return "wait"
        if last_reminder_at is not None:
            since_last = now_utc - last_reminder_at.astimezone(timezone.utc)
            if since_last < minimum_interval:
                return "wait"
        return "final"

    if time_left > timedelta(hours=4):
        interval_minutes = 120
    elif time_left >= timedelta(hours=2):
        interval_minutes = 60
    else:
        interval_minutes = 30

    estimated_upper_minutes = sum(
        estimate[1]
        for title in pending_titles
        if (estimate := estimate_task_minutes(title)) is not None
    )
    if timedelta(minutes=estimated_upper_minutes) >= time_left / 2:
        interval_minutes = max(30, interval_minutes // 2)

    anchor = last_reminder_at if last_reminder_at is not None else pending_since
    elapsed = now_utc - anchor.astimezone(timezone.utc)
    return "regular" if elapsed >= timedelta(minutes=interval_minutes) else "wait"
