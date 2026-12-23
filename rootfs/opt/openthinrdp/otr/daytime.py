"""The clock times of the settings and the jobs."""

import contextlib
import re
from datetime import datetime, timedelta
from datetime import time as Time


def clock(text: str) -> Time | None:
    """hh:mm as the settings and the daily jobs write it."""
    with contextlib.suppress(ValueError):
        return Time.fromisoformat(text) if re.fullmatch(r"[0-9]{2}:[0-9]{2}", text) else None
    return None


def latest(now: datetime, at: Time) -> datetime:
    """The last time the clock showed AT: today's, else yesterday's."""
    today = datetime.combine(now.date(), at)
    return today if today <= now else today - timedelta(days=1)
