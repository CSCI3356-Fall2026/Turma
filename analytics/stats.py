"""Shapes the dashboards hand to templates: breakdowns (labelled counts for bar lists) and trends
(counts per time bucket, with the comparison period alongside). Shared by user_stats and
club_stats so both pages draw with the same components."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from core.clock import now

from .periods import (Bucket, Change, Selection, aligned_buckets, bucket_index, buckets, change,
                      count_by_bucket, granularity)

TOP_ROWS = 8  # a breakdown shows this many rows; the rest are summed into "Other"


@dataclass
class Row:
    label: str
    count: int
    prev: int | None = None  # same row in the comparison period (None with no comparison)
    note: str = ""  # small text after the label, e.g. "your club"
    highlight: bool = False  # e.g. one of your profile interests

    @property
    def change(self) -> Change:
        return change(self.count, self.prev)


@dataclass
class Breakdown:
    rows: list[Row] = field(default_factory=list)
    total: int = 0  # what the shares are out of (an event can carry several tags, so not sum(rows))

    @property
    def max(self) -> int:
        return max((r.count for r in self.rows), default=0)

    def share(self, row: Row) -> float:
        return row.count / self.total * 100 if self.total else 0.0

    def __bool__(self) -> bool:
        return bool(self.rows)


def breakdown(cur: Counter, prev: Counter | None, total: int, *, label=str, note=None, highlight=None,
              top: int = TOP_ROWS) -> Breakdown:
    """Rows for the biggest keys in `cur`, largest first (ties alphabetical). Keys past `top` are
    summed into one "Other" row. `label`, `note`, `highlight` map a key to its row's text/flag."""
    keys = sorted((k for k, n in cur.items() if n), key=lambda k: (-cur[k], label(k)))
    rows = [Row(label(k), cur[k], prev.get(k, 0) if prev is not None else None,
                note(k) if note else "", bool(highlight and highlight(k))) for k in keys[:top]]
    rest = keys[top:]
    if rest:
        rows.append(Row("Other", sum(cur[k] for k in rest),
                        sum(prev.get(k, 0) for k in rest) if prev is not None else None))
    return Breakdown(rows, total)


@dataclass
class Trend:
    labels: list[str]
    values: list[int]
    prev: list[int] | None = None  # the comparison period, bucket for bucket
    unit: str = "day"  # "day" | "week" | "month"
    compare_label: str = ""

    @property
    def total(self) -> int:
        return sum(self.values)

    @property
    def empty(self) -> bool:
        return not any(self.values) and not any(self.prev or [])


@dataclass
class TrendBuckets:
    """The buckets for one selection: the period's, and the comparison's lined up with them."""
    current: list[Bucket]
    compare: list[Bucket] | None
    unit: str
    compare_label: str

    @classmethod
    def for_selection(cls, sel: Selection) -> "TrendBuckets":
        cur = buckets(sel.period)
        prev = aligned_buckets(cur, sel.compare, sel.compare_mode) if sel.compare else None
        return cls(cur, prev, granularity(sel.period), sel.compare.label if sel.compare else "")

    def trend(self, moments: Iterable, prev_moments: Iterable | None = None) -> Trend:
        """Count datetimes into the buckets (the comparison's into theirs)."""
        prev = count_by_bucket(self.compare, prev_moments or []) if self.compare is not None else None
        return Trend([b.label for b in self.current], count_by_bucket(self.current, moments), prev,
                     self.unit, self.compare_label)

    def weighted(self, pairs: Iterable, prev_pairs: Iterable | None = None) -> Trend:
        """Like trend(), but each (datetime, amount) pair adds its amount (e.g. an event's RSVPs)."""
        def fill(bucket_list, items):
            out = [0] * len(bucket_list)
            for dt, amount in items:
                i = bucket_index(bucket_list, dt)
                if i is not None:
                    out[i] += amount
            return out

        prev = fill(self.compare, prev_pairs or []) if self.compare is not None else None
        return Trend([b.label for b in self.current], fill(self.current, pairs), prev, self.unit, self.compare_label)


    def sampled(self, level, prev_level=None) -> Trend:
        """A level read at the end of each bucket (e.g. member count), rather than a count of
        things inside it. `level(moment)` is called with each bucket's end, never later than now."""
        def at(bucket_list, fn):
            t = now()
            return [fn(min(b.end, t)) for b in bucket_list]

        prev = at(self.compare, prev_level or level) if self.compare is not None else None
        return Trend([b.label for b in self.current], at(self.current, level), prev, self.unit, self.compare_label)


def ratio(num: float, den: float) -> float | None:
    """num / den, or None when den is 0 (an average or rate of nothing)."""
    return num / den if den else None


def change_of(cur: float | None, prev: float | None) -> Change | None:
    """A Change for values that may be undefined (averages, rates): None when the current one is;
    no comparison when the previous one is (or there's no comparison period)."""
    return None if cur is None else change(cur, prev)
