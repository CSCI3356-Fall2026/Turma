"""The app clock, with an optional demo clock (spec §3.1).

The real clock is the default. With settings.DEMO_CLOCK on (always in tests), now() is
Friday, October 17, 2025, 5:30pm America/New_York, advancing in real time from server start. Every "tonight",
"this week", relative time and greeting uses now(), so the seeded app matches
the mockups. Use core.clock.now() everywhere instead of django.utils.timezone.now().
"""

import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings

ET = ZoneInfo("America/New_York")
DEMO_START = datetime(2025, 10, 17, 17, 30, tzinfo=ET)

_started = time.monotonic()
_offset = timedelta(0)  # tests can shift the clock


def now() -> datetime:
    if not settings.DEMO_CLOCK:
        return datetime.now(ET) + _offset
    return DEMO_START + timedelta(seconds=time.monotonic() - _started) + _offset


def advance(delta: timedelta) -> None:
    """Tests only: move the clock forward."""
    global _offset
    _offset += delta


def reset() -> None:
    """Tests only: undo advance()."""
    global _offset, _started
    _offset = timedelta(0)
    _started = time.monotonic()
