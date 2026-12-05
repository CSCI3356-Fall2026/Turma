"""Time ranges for the dashboards: presets or a custom range, a comparison period, and the
buckets a trend chart is drawn in. Pure date logic, all in America/New_York.

A Period covers whole days, `first` to `last` inclusive; `start` / `end` are the matching
datetimes (end exclusive, midnight after `last`). Query parameters, as the range form sends them:

    range=30d|90d|semester|12m|all|custom   (default 30d)
    from=YYYY-MM-DD&to=YYYY-MM-DD           (custom only)
    compare=prev|year|none                  (default: prev; year for "semester"; none for "all")

`prev` compares with the same number of days right before; `year` with the same dates a year
earlier. Bad input never errors: it falls back to the default with a message to show.
"""

from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from core.fmt import MONTHS, et, start_of_day
from core.fmt import today as fmt_today

PRESETS = [("30d", "Past 30 days"), ("90d", "Past 90 days"), ("semester", "This semester"),
           ("12m", "Past 12 months"), ("all", "All time"), ("custom", "Custom")]
PRESET_KEYS = {k for k, _ in PRESETS}
DEFAULT_PRESET = "30d"
COMPARE_MODES = [("prev", "Previous period"), ("year", "Same dates last year"), ("none", "No comparison")]
COMPARE_KEYS = {k for k, _ in COMPARE_MODES}
MAX_SPAN_DAYS = 3 * 366  # a custom range can cover at most about 3 years
ALL_TIME_FALLBACK_DAYS = 3 * 365  # "all" when the caller doesn't say where its data starts

DAILY_UP_TO = 45  # days; longer ranges are drawn by week
WEEKLY_UP_TO = 183  # days; longer ranges are drawn by month


# ---------------------------------------------------------------- dates

def year_earlier(d: date) -> date:
    """The same date a year before (Feb 29 becomes Feb 28)."""
    try:
        return d.replace(year=d.year - 1)
    except ValueError:
        return d.replace(year=d.year - 1, day=28)


def range_text(first: date, last: date) -> str:
    """'Oct 3, 2025', 'Sep 1 – Oct 17, 2025' or 'Dec 1, 2024 – Jan 5, 2025'."""
    def md(d: date) -> str:
        return f"{MONTHS[d.month - 1]} {d.day}"

    if first == last:
        return f"{md(first)}, {first.year}"
    if first.year == last.year:
        return f"{md(first)} – {md(last)}, {last.year}"
    return f"{md(first)}, {first.year} – {md(last)}, {last.year}"


def semester_of(d: date) -> tuple[str, date]:
    """BC's term containing d and its first day: Spring (Jan–May), Summer (Jun to mid-Aug) or
    Fall (mid-Aug to Dec)."""
    if d.month <= 5:
        return f"Spring {d.year}", date(d.year, 1, 1)
    if d < date(d.year, 8, 15):
        return f"Summer {d.year}", date(d.year, 6, 1)
    return f"Fall {d.year}", date(d.year, 8, 15)


# ---------------------------------------------------------------- periods

@dataclass(frozen=True)
class Period:
    first: date  # inclusive
    last: date  # inclusive
    label: str = ""

    @property
    def days(self) -> int:
        return (self.last - self.first).days + 1

    @property
    def start(self) -> datetime:
        return start_of_day(self.first)

    @property
    def end(self) -> datetime:
        """Exclusive: midnight after the last day."""
        return start_of_day(self.last + timedelta(days=1))

    @property
    def text(self) -> str:
        return range_text(self.first, self.last)

    def contains(self, dt: datetime) -> bool:
        return self.start <= dt < self.end


def previous(period: Period, mode: str = "prev") -> Period | None:
    """The comparison period: the same number of days right before ("prev"), the same dates a
    year earlier ("year"), or None ("none")."""
    if mode == "prev":
        last = period.first - timedelta(days=1)
        first = last - timedelta(days=period.days - 1)
        return Period(first, last, f"the previous {period.days} days")
    if mode == "year":
        return Period(year_earlier(period.first), year_earlier(period.last), "the same dates last year")
    return None


@dataclass
class Selection:
    """What the range form asked for, resolved: the period, its comparison and how to redraw it."""
    preset: str
    period: Period
    compare_mode: str
    compare: Period | None
    custom_from: str = ""  # echoed back into the date inputs
    custom_to: str = ""
    error: str = ""

    @property
    def params(self) -> dict[str, str]:
        """Query parameters that reproduce this selection (for tab links and the form)."""
        out = {"range": self.preset, "compare": self.compare_mode}
        if self.preset == "custom":
            out |= {"from": self.period.first.isoformat(), "to": self.period.last.isoformat()}
        return out

    @property
    def compare_phrase(self) -> str:
        """'vs. the previous 30 days' (or '' with no comparison)."""
        return f"vs. {self.compare.label}" if self.compare else ""


def _preset_period(preset: str, today: date, earliest: date) -> Period:
    if preset == "90d":
        return Period(today - timedelta(days=89), today, "Past 90 days")
    if preset == "12m":
        return Period(year_earlier(today) + timedelta(days=1), today, "Past 12 months")
    if preset == "semester":
        name, first = semester_of(today)
        return Period(first, today, f"{name} so far")
    if preset == "all":
        return Period(min(earliest, today), today, "All time")
    return Period(today - timedelta(days=29), today, "Past 30 days")


def _parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        return None


def parse_range(params, *, today: date | None = None, earliest: date | None = None) -> Selection:
    """Read range / from / to / compare from a QueryDict (or dict). `earliest` is where "All time"
    starts (e.g. when the account or club was created)."""
    today = today or fmt_today()
    earliest = earliest or today - timedelta(days=ALL_TIME_FALLBACK_DAYS)
    preset = params.get("range") or DEFAULT_PRESET
    if preset not in PRESET_KEYS:
        preset = DEFAULT_PRESET
    error = ""
    raw_from, raw_to = params.get("from", ""), params.get("to", "")

    if preset == "custom":
        first, last = _parse_date(raw_from), _parse_date(raw_to)
        if first is None or last is None:
            error = "Pick both a start and an end date."
        elif first > last:
            error = "The start date has to be before the end date."
        elif first > today:
            error = "Pick dates that have already started."
        elif (min(last, today) - first).days + 1 > MAX_SPAN_DAYS:
            error = "Custom ranges can cover up to 3 years."
        if error:
            preset, period = DEFAULT_PRESET, _preset_period(DEFAULT_PRESET, today, earliest)
        else:
            last = min(last, today)  # nothing to count after today
            period = Period(first, last, range_text(first, last))
    else:
        period = _preset_period(preset, today, earliest)

    default_mode = {"semester": "year", "all": "none"}.get(preset, "prev")
    mode = params.get("compare") or default_mode
    if mode not in COMPARE_KEYS or preset == "all":
        mode = default_mode
    return Selection(preset, period, mode, previous(period, mode),
                     custom_from=raw_from if preset == "custom" or error else "",
                     custom_to=raw_to if preset == "custom" or error else "", error=error)


# ---------------------------------------------------------------- buckets for trend charts

@dataclass(frozen=True)
class Bucket:
    first: date
    last: date  # inclusive
    label: str

    @property
    def start(self) -> datetime:
        return start_of_day(self.first)

    @property
    def end(self) -> datetime:
        return start_of_day(self.last + timedelta(days=1))


def granularity(period: Period) -> str:
    if period.days <= DAILY_UP_TO:
        return "day"
    if period.days <= WEEKLY_UP_TO:
        return "week"
    return "month"


def _month_after(d: date) -> date:
    return date(d.year + (d.month == 12), d.month % 12 + 1, 1)


def buckets(period: Period, unit: str | None = None) -> list[Bucket]:
    """Consecutive buckets covering the period: days, weeks (Mon–Sun) or calendar months, the
    first and last clipped to the period. Labels are the bucket's first day ('Oct 3') or, by
    month, 'Oct 2025'."""
    unit = unit or granularity(period)
    out, d = [], period.first
    while d <= period.last:
        if unit == "day":
            nxt = d + timedelta(days=1)
        elif unit == "week":
            nxt = d - timedelta(days=d.weekday()) + timedelta(days=7)
        else:
            nxt = _month_after(d)
        last = min(nxt - timedelta(days=1), period.last)
        label = f"{MONTHS[d.month - 1]} {d.year}" if unit == "month" else f"{MONTHS[d.month - 1]} {d.day}"
        out.append(Bucket(d, last, label))
        d = nxt
    return out


def aligned_buckets(current: list[Bucket], compare: Period, mode: str) -> list[Bucket]:
    """The comparison period cut to line up with `current`, bucket for bucket, so the two series
    can be drawn on one chart: shifted back by the period length ("prev") or a year ("year")."""
    if not current:
        return []
    if mode == "year":
        def shift(d: date) -> date:
            return year_earlier(d)
    else:
        delta = current[0].first - compare.first

        def shift(d: date) -> date:
            return d - delta
    return [Bucket(shift(b.first), shift(b.last), b.label) for b in current]


def bucket_index(bucket_list: list[Bucket], dt: datetime | date) -> int | None:
    """Which bucket a moment (or ET date) falls in, or None if outside them all."""
    if not bucket_list:
        return None
    d = et(dt).date() if isinstance(dt, datetime) else dt
    i = bisect_right([b.first for b in bucket_list], d) - 1
    if i < 0 or d > bucket_list[i].last:
        return None
    return i


def count_by_bucket(bucket_list: list[Bucket], moments) -> list[int]:
    """How many of `moments` (datetimes) fall in each bucket."""
    counts = [0] * len(bucket_list)
    for dt in moments:
        i = bucket_index(bucket_list, dt)
        if i is not None:
            counts[i] += 1
    return counts


# ---------------------------------------------------------------- change between periods

@dataclass(frozen=True)
class Change:
    value: float
    prev: float | None  # None with no comparison
    diff: float | None = field(default=None)
    pct: float | None = field(default=None)  # None when there's nothing to compare with (prev 0)

    @property
    def direction(self) -> str:
        """'up' | 'down' | 'flat' | '' (no comparison)."""
        if self.diff is None:
            return ""
        return "up" if self.diff > 0 else "down" if self.diff < 0 else "flat"


def pct_change(cur: float, prev: float | None) -> float | None:
    """Percent change from prev to cur, or None when prev is 0 or missing."""
    if not prev:
        return None
    return (cur - prev) / prev * 100


def change(cur: float, prev: float | None) -> Change:
    if prev is None:
        return Change(cur, None)
    return Change(cur, prev, cur - prev, pct_change(cur, prev))
