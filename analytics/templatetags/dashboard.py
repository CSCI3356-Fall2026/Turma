"""Dashboard components: {% load dashboard %}, then

    {% range_form selection keep=extra_params today=today %}   period + comparison controls
    {% stat "Events" change kind="count" good="up" hint="…" %}  one figure with its change
    {% bars breakdown kind="count" share_of="events" hidden="…" empty="…" %}   bar list
    {% grid grid lead="Best:" empty="…" %}                     weekday × time-of-day table
    {% trend trend what="RSVPs" shape="columns" %}             columns per bucket (or shape="line"
                                                               for levels), comparison in gray

kind is "count", "avg" (one decimal) or "pct"; good is the welcome direction ("up", "down" or
"none"). Templates live in templates/analytics/_*.html; geometry and formatting in analytics/charts.py.
"""

from urllib.parse import urlencode

from django import template

from analytics import charts, periods
from analytics.periods import COMPARE_MODES, PRESETS

register = template.Library()

ARROWS = {"up": "▲", "down": "▼", "flat": "–"}


@register.inclusion_tag("analytics/_range.html")
def range_form(sel, keep=None, today=None, filters=None):
    """`filters`: analytics.filters.Filter selects shown under the period (they submit at once)."""
    keep = keep or {}
    filters = filters or []
    on = [f for f in filters if f.active]
    return {
        "filters": filters,
        "filtering": [f.value_text for f in on],
        "notes": [f.note for f in on if f.note],
        "clear": urlencode({**sel.params, **keep}),
        "sel": sel,
        "shown_preset": "custom" if sel.error else sel.preset,
        "shown_compare": "custom" if sel.compare_error else sel.compare_mode,
        "presets": PRESETS,
        "compare_modes": COMPARE_MODES,
        "keep": keep,
        "today": today,
    }


@register.inclusion_tag("analytics/_stat.html")
def stat(label, change, kind="count", good="up", hint=""):
    """`change` is a periods.Change, a plain number (shown without a comparison), or None for a
    value that doesn't exist yet (an average of no events), shown as a dash."""
    if isinstance(change, (int, float)):
        change = periods.change(change, None)
    quiet = change is not None and not change.value and not change.prev  # 0 then, 0 now: say nothing
    return {
        "label": label,
        "value": charts.fmt_value(change.value if change is not None else None, kind),
        "delta": "" if quiet else charts.fmt_delta(change, kind),
        "prev": charts.fmt_value(change.prev, kind) if change is not None and change.prev is not None and not quiet else "",
        "tone": charts.tone(change, good),
        "arrow": ARROWS.get(change.direction, "") if change is not None else "",
        "hint": hint,
    }


@register.inclusion_tag("analytics/_bars.html")
def bars(breakdown, kind="count", share_of="", good="up", hidden="", empty="Nothing to show yet.", sparse="",
         more=""):
    """`breakdown` is a stats.Breakdown, or None when privacy rules hide it (`hidden` says why).
    `sparse` is shown instead when every group was too small to name (only "Other" is left).
    `more` names what a multi-valued breakdown left out: "+ 4 {more}"."""
    if breakdown is not None and sparse and breakdown.only_other:
        return {"rows": [], "compared": False, "hidden": sparse, "empty": empty}
    rows = charts.bar_rows(breakdown, kind, share_of, good) if breakdown else []
    return {
        "rows": rows,
        "compared": any(r.prev_x is not None for r in rows),
        "hidden": hidden if breakdown is None else "",
        "empty": empty,
        "folded": breakdown.folded if breakdown else 0,
        "more": more,
    }


@register.simple_tag
def delta(change, kind="count"):
    """A change as small inline text for tables: ' +2' / ' −1' ('' with no comparison or no change)."""
    from django.utils.html import format_html

    text = charts.fmt_delta(change, kind)
    if not text or text == "No change":
        return ""
    return format_html(' <span class="an-delta-inline {}">{}</span>', charts.tone(change), text.split(" (")[0])


@register.inclusion_tag("analytics/_grid.html")
def grid(grid, lead="Busiest:", empty="Nothing to show yet."):
    """A weekday × time-of-day table (analytics.insights.Grid); `lead` introduces its top cell."""
    return {"grid": grid, "lead": lead, "empty": empty}


@register.inclusion_tag("analytics/_trend.html")
def trend(trend, what="", kind="count", shape="columns"):
    chart = charts.trend_chart(trend, kind, what, shape) if trend is not None else None
    return {"chart": chart, "what": what, "empty": trend is None or trend.empty}
