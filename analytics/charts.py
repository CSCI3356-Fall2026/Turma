"""Chart geometry and number formatting for the dashboard components (templates/analytics/).

Charts are drawn server-side: Python works out every coordinate as a percentage, the template
draws the lines in an SVG stretched to its box (strokes keep their width with
vector-effect="non-scaling-stroke") and puts text, dots and hover targets in HTML on top, so
labels stay crisp at any width. static/js/analytics.js only adds the hover readout; without it
every number is still in the "Show as table" view.
"""

import math
from dataclasses import dataclass, field

from core.fmt import compact_count

from .periods import Change
from .stats import Breakdown, Trend

MAX_X_LABELS = 6
# Inside the plot box (percent): room above the top tick so the line never touches the edge.
TOP_PAD = 6


# ---------------------------------------------------------------- numbers

def fmt_value(v: float | None, kind: str = "count") -> str:
    """'1,284' / '12.9K' (count), '1.8' (avg), '56%' (pct), '$12' / '$12.50' (money); '–' for nothing."""
    if v is None:
        return "–"
    if kind == "money":
        return f"${v:,.0f}" if v == int(v) else f"${v:,.2f}"
    if kind == "pct":
        return f"{round(v)}%"
    if kind == "avg":
        return f"{v:.1f}".removesuffix(".0") if v < 100 else f"{round(v):,}"
    v = round(v)
    return f"{v:,}" if abs(v) < 10_000 else compact_count(v)


def fmt_delta(c: Change | None, kind: str = "count") -> str:
    """'+3 (+50%)', '−2 (−20%)', '+3' (from zero: no percentage), 'No change', or '' with no
    comparison. Percent-kind values change by points: '+4 pts'."""
    if c is None or c.diff is None:
        return ""
    if c.diff == 0:
        return "No change"
    sign = "+" if c.diff > 0 else "−"
    size = abs(c.diff)
    if kind == "pct":
        return f"{sign}{round(size)} pts"
    if kind == "money":
        amount = fmt_value(size, "money")
        return f"{sign}{amount}" if c.pct is None else f"{sign}{amount} ({sign}{round(abs(c.pct))}%)"
    amount = f"{size:.1f}".removesuffix(".0") if kind == "avg" else f"{round(size):,}"
    if c.pct is None:
        return f"{sign}{amount}"
    return f"{sign}{amount} ({sign}{round(abs(c.pct))}%)"


def tone(c: Change | None, good: str = "up") -> str:
    """'good' | 'bad' | 'flat' | '' — whether the change is welcome. good="down" for things like
    departures; good="none" when neither direction is better."""
    if c is None or not c.direction:
        return ""
    if c.direction == "flat" or good == "none":
        return "flat"
    return "good" if c.direction == good else "bad"


# ---------------------------------------------------------------- axis

def nice_ticks(top: float, count: int = 4) -> list[float]:
    """Round tick values from 0 covering `top`: steps of 1, 2 or 5 × 10^k, at most `count`
    intervals. Never fewer than 0..1."""
    if top <= 0:
        return [0, 1]
    raw = top / count
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 5, 10) if m * mag >= raw)
    if step < 1:
        step = 1
    n = math.ceil(top / step - 1e-9)
    return [i * step for i in range(n + 1)]


# ---------------------------------------------------------------- trend chart

@dataclass
class Point:
    i: int
    x: float  # percent from the left (a column's center)
    y: float  # percent from the top
    label: str
    value: float
    prev: float | None
    prev_y: float | None

    segments: list[tuple[str, str, float, float]] = field(default_factory=list)  # (key, label, value, height %)

    @property
    def height(self) -> float:
        """A column's height, percent of the plot."""
        return 100 - self.y

    @property
    def prev_height(self) -> float:
        return 100 - self.prev_y if self.prev_y is not None else 0


@dataclass
class TrendChart:
    points: list[Point]
    path: str  # current series, in a 0..100 viewBox
    area: str  # the same, closed to the baseline (a light wash)
    prev_path: str  # comparison series ('' with none)
    ticks: list[tuple[str, float]]  # (text, y percent)
    x_labels: list[Point]  # the points whose labels are printed under the axis
    compare_label: str
    kind: str
    summary: str  # one sentence for screen readers
    col_width: float = field(default=0)  # each bucket's slot width, percent
    shape: str = "line"  # "line" (levels, e.g. members) | "columns" (counts per bucket)
    has_prev: bool = False
    parts: list[tuple[str, str]] = field(default_factory=list)  # stacked layers: (key, label), bottom first

    @property
    def last(self) -> Point:
        return self.points[-1]


def _x(i: int, n: int, shape: str = "line") -> float:
    if shape == "columns":
        return (i + 0.5) / n * 100  # centered in its slot
    return 50.0 if n == 1 else i / (n - 1) * 100


def _line(xy: list[tuple[float, float]]) -> str:
    return " ".join(f"{'M' if k == 0 else 'L'}{x:.2f} {y:.2f}" for k, (x, y) in enumerate(xy))


def trend_chart(trend: Trend, kind: str = "count", what: str = "", shape: str = "line") -> TrendChart | None:
    """Geometry for a Trend, or None when there's nothing to draw (no buckets). Counts per bucket
    read best as columns (sparse days don't turn into spikes); levels over time as a line."""
    n = len(trend.values)
    if n == 0:
        return None
    prev = trend.prev if trend.prev is not None and len(trend.prev) == n else None
    ticks = nice_ticks(max([*trend.values, *(prev or [])], default=0))
    top = ticks[-1]

    def y(v: float) -> float:
        return 100 - (v / top) * (100 - TOP_PAD)

    points = [Point(i, _x(i, n, shape), y(v), trend.labels[i], v, prev[i] if prev else None,
                    y(prev[i]) if prev else None) for i, v in enumerate(trend.values)]
    if trend.parts and shape == "columns":
        for p in points:
            p.segments = [(part.key, part.label, part.values[p.i], part.values[p.i] / top * (100 - TOP_PAD))
                          for part in trend.parts]
    if shape == "columns":
        path = area = prev_path = ""
    else:
        path = _line([(p.x, p.y) for p in points])
        area = f"{path} L{points[-1].x:.2f} 100 L{points[0].x:.2f} 100 Z" if n > 1 else ""
        prev_path = _line([(p.x, p.prev_y) for p in points]) if prev else ""

    step = max(1, math.ceil(n / MAX_X_LABELS))
    shown = list(range(0, n, step))
    if n - 1 - shown[-1] < step / 2 and len(shown) > 1:
        shown[-1] = n - 1  # end on the last bucket without crowding the one before it
    elif shown[-1] != n - 1:
        shown.append(n - 1)

    total = sum(trend.values)
    summary = f"{what or 'Total'}: {fmt_value(total, kind)} from {trend.labels[0]} to {trend.labels[-1]}"
    if prev:
        summary += f", compared with {fmt_value(sum(prev), kind)} over {trend.compare_label}"
    return TrendChart(points, path, area, prev_path, [(fmt_value(t, kind), y(t)) for t in ticks],
                      [points[i] for i in shown], trend.compare_label, kind, summary + ".",
                      col_width=100 / n, shape=shape, has_prev=prev is not None,
                      parts=[(part.key, part.label) for part in trend.parts or []] if shape == "columns" else [])


# ---------------------------------------------------------------- bar list

@dataclass
class BarRow:
    label: str
    note: str
    highlight: bool
    value_text: str
    width: float  # percent of the track
    prev_x: float | None  # where the comparison tick sits, percent (None: none)
    prev_text: str
    delta: str
    tone: str
    share_text: str  # "40% of members"


def bar_rows(b: Breakdown, kind: str = "count", share_of: str = "", good: str = "up") -> list[BarRow]:
    """Rows for the horizontal bar list. Bars share one scale (the largest of this and the
    comparison period), so a tick for "before" can sit on the same track."""
    top = max([r.count for r in b.rows] + [r.prev or 0 for r in b.rows] + [1])
    out = []
    for r in b.rows:
        c = r.change
        out.append(BarRow(
            label=r.label, note=r.note, highlight=r.highlight, value_text=fmt_value(r.count, kind),
            width=r.count / top * 100,
            prev_x=(r.prev / top * 100) if r.prev else None,  # no tick for 0: "was 0" says it
            prev_text=fmt_value(r.prev, kind) if r.prev is not None else "",
            delta=fmt_delta(c, kind), tone=tone(c, good),
            share_text=f"{round(b.share(r))}% of {share_of}" if share_of and b.total else "",
        ))
    return out
