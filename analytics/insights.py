"""Small building blocks for the extra insights: when things happen (weekday × time of day),
how long before an event people RSVP, and streaks of active weeks. Pure Python over rows the
stats modules already fetched; every function is deterministic and unit-tested."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from core.fmt import WEEKDAYS, et

from .periods import Change
from .stats import Breakdown, Row, change_of

DAYPARTS = ["Morning", "Afternoon", "Evening"]  # before noon, noon to 5pm, after 5pm (Boston time)
LEAD_TIMES = ["Same day", "1–3 days before", "4–7 days before", "More than a week before"]


def daypart(dt: datetime) -> int:
    h = et(dt).hour
    return 0 if h < 12 else 1 if h < 17 else 2


# ---------------------------------------------------------------- weekday × time-of-day grid

@dataclass
class Cell:
    value: float | None  # None: nothing happened here (an average of no events)
    text: str
    level: int  # 0 (empty) .. 4 (the busiest), for the shading
    n: int  # how many events it's based on


@dataclass
class Grid:
    rows: list[tuple[str, list[Cell]]]  # (weekday, cells per daypart)
    cols: list[str] = field(default_factory=lambda: list(DAYPARTS))
    kind: str = "count"  # "count" | "avg"
    best: str = ""  # "Thursday evening" (the top cell), or "" when empty

    @property
    def empty(self) -> bool:
        return not any(c.n for _, cells in self.rows for c in cells)


def _level(v: float | None, top: float) -> int:
    if not v or not top:
        return 0
    return min(4, 1 + int(v / top * 4 - 1e-9))


WEEKDAYS_LONG = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def week_grid(pairs, kind: str = "count") -> Grid:
    """`pairs` = (start, amount). kind "count" sums amounts per cell; "avg" averages them over the
    events in the cell (e.g. RSVPs per event)."""
    total, n = Counter(), Counter()
    for start, amount in pairs:
        key = (et(start).weekday(), daypart(start))
        total[key] += amount
        n[key] += 1
    vals = {k: (total[k] / n[k] if kind == "avg" else total[k]) for k in n}
    top = max(vals.values(), default=0)
    rows = []
    for d in range(7):
        cells = []
        for p in range(3):
            v = vals.get((d, p))
            text = "" if not n[(d, p)] else (f"{v:.1f}".removesuffix(".0") if kind == "avg" else str(round(v)))
            cells.append(Cell(v, text, _level(v, top), n[(d, p)]))
        rows.append((WEEKDAYS[d], cells))
    best = ""
    if top:
        d, p = max(vals, key=lambda k: (vals[k], n[k], -k[0], -k[1]))
        best = f"{WEEKDAYS_LONG[d]} {DAYPARTS[p].lower()}"
    return Grid(rows, kind=kind, best=best)


# ---------------------------------------------------------------- lead time

def lead_bucket(rsvp_at: datetime, start: datetime) -> int:
    days = (et(start).date() - et(rsvp_at).date()).days
    return 0 if days <= 0 else 1 if days <= 3 else 2 if days <= 7 else 3


def ordered(cur: Counter, prev: Counter | None, labels: list[str]) -> Breakdown:
    """A breakdown over fixed categories in a fixed order (keys are their indexes); empty
    categories are kept so the shape reads at a glance."""
    total = sum(cur.values())
    if not total:
        return Breakdown([], 0)
    return Breakdown([Row(label, cur.get(i, 0), prev.get(i, 0) if prev is not None else None)
                      for i, label in enumerate(labels)], total)


def lead_times(pairs, prev_pairs=None) -> Breakdown:
    """`pairs` = (rsvp created_at, event start): how far ahead people RSVP."""
    def count(ps):
        return Counter(lead_bucket(r, s) for r, s in ps)

    return ordered(count(pairs), count(prev_pairs) if prev_pairs is not None else None, LEAD_TIMES)


# ---------------------------------------------------------------- streaks

def _week(d: date) -> date:
    return d - timedelta(days=d.weekday())


@dataclass
class Streak:
    current: int  # weeks in a row up to this week (or last week, if this one is still empty)
    longest: int


def week_streaks(starts, today: date) -> Streak:
    weeks = sorted({_week(et(s).date()) for s in starts})
    longest = run = 0
    prev = None
    for w in weeks:
        run = run + 1 if prev is not None and w - prev == timedelta(days=7) else 1
        longest = max(longest, run)
        prev = w
    this = _week(today)
    have = set(weeks)
    w = this if this in have else this - timedelta(days=7)
    current = 0
    while w in have:
        current += 1
        w -= timedelta(days=7)
    return Streak(current, longest)


def share(part: int, whole: int) -> float | None:
    return part / whole * 100 if whole else None


def share_change(part: int, whole: int, prev_part: int | None, prev_whole: int | None) -> Change | None:
    """A percentage and its change, e.g. the share of members who came to something."""
    return change_of(share(part, whole), share(prev_part, prev_whole) if prev_whole is not None else None)

