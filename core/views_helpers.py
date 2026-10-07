"""Helpers shared by page views."""

from datetime import date

from django.http import HttpRequest

from core.fmt import MONTHS_LONG, today
from events.services import month_grid, month_nav


def parse_month(value: str | None) -> tuple[int, int]:
    """'2025-10' → (2025, 10); falls back to the current demo month."""
    t = today()
    try:
        y, m = (int(x) for x in (value or "").split("-")[:2])
        if 1 <= m <= 12 and 2000 < y < 2100:
            return y, m
    except ValueError:
        pass
    return t.year, t.month


def parse_day(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def calendar_context(request: HttpRequest, event_days: set[date], *, month_param: str = "month",
                     day_param: str = "day", selected: date | None = None) -> dict:
    """Context for components/cal.html. Prev/next keep the other query params."""
    y, m = parse_month(request.GET.get(month_param))
    nav = month_nav(y, m)

    def url(**over: str) -> str:
        q = request.GET.copy()
        for k, v in over.items():
            if v:
                q[k] = v
            else:
                q.pop(k, None)
        return f"?{q.urlencode()}"

    base = request.GET.copy()
    base.pop(day_param, None)
    base[month_param] = f"{y}-{m:02d}"
    prefix = f"?{base.urlencode()}&{day_param}="
    return {
        "label": MONTHS_LONG[m - 1],
        "cells": month_grid(y, m, event_days, selected),
        "prev_url": url(**{month_param: nav["prev"], day_param: ""}),
        "next_url": url(**{month_param: nav["next"], day_param: ""}),
        "day_url_prefix": prefix,
        "year": y,
        "month": m,
    }
