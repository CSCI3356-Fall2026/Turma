"""Core pages: 404, Calendar (spec §11.4) and Search (spec §11.11)."""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import path

from core.fmt import et, short_date, start_of_day
from core.search import search as run_search
from core.views_helpers import calendar_context, parse_day
from events.services import agenda, agenda_meta, event_days, group_agenda

CAL_KINDS = [("all", "All"), ("events", "Events"), ("club", "Club meetings")]
SEARCH_SCOPES = [("all", "All"), ("events", "Events"), ("clubs", "Clubs"), ("market", "Market"), ("people", "People")]


def not_found(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    return render(request, "404.html", status=404)


def _url(request: HttpRequest, **over: str) -> str:
    q = request.GET.copy()
    for k, v in over.items():
        if v:
            q[k] = v
        else:
            q.pop(k, None)
    s = q.urlencode()
    return f"?{s}" if s else request.path


def calendar(request: HttpRequest) -> HttpResponse:
    me = request.user
    kind = request.GET.get("kind") if request.GET.get("kind") in ("events", "club") else "all"
    day = parse_day(request.GET.get("day"))
    ctx: dict = {
        "kind": kind,
        "kinds": [{"key": k, "label": label, "on": k == kind, "url": _url(request, kind="" if k == "all" else k)}
                  for k, label in CAL_KINDS],
        "day": day,
        "show_all_url": _url(request, day=""),
        "failed": getattr(request, "fail_mode", False),
    }
    if ctx["failed"]:
        ctx["cal"] = calendar_context(request, set(), selected=day)
        return render(request, "core/calendar.html", ctx)
    items = agenda(me, kind)
    ctx["cal"] = calendar_context(request, event_days([i.event for i in items]), selected=day)
    shown = [i for i in items if et(i.event.start).date() == day] if day else items
    ctx["groups"] = [
        {"name": name, "rows": [{"item": i, "meta": agenda_meta(i), "meta_d": agenda_meta(i, with_host=True)} for i in rows]}
        for name, rows in group_agenda(shown)
    ]
    ctx["has_items"] = bool(items)
    ctx["day_label"] = short_date(start_of_day(day)) if day else ""
    return render(request, "core/calendar.html", ctx)


def search(request: HttpRequest) -> HttpResponse:
    q = request.GET.get("q", "").strip()[:100]
    scope = request.GET.get("scope", "all")
    ctx: dict = {"failed": getattr(request, "fail_mode", False), "q": q}
    res = run_search(request.user, "" if ctx["failed"] else q, scope)
    ctx["res"] = res
    ctx["scopes"] = [{"key": k, "label": label, "on": k == res.scope, "url": _url(request, scope="" if k == "all" else k)}
                     for k, label in SEARCH_SCOPES]
    return render(request, "core/search.html", ctx)


def credits(request: HttpRequest) -> HttpResponse:
    """Photo credits for every photo in the app (their licenses require attribution). Public."""
    import json

    from accounts.landing import PHOTO_CREDITS
    from core.seed_images import SEED_DIR

    groups = [("Landing page", PHOTO_CREDITS)]
    for name, title in [("credits_events_clubs.json", "Events and clubs"), ("credits_listings.json", "Marketplace")]:
        path = SEED_DIR / name
        if path.exists():
            groups.append((title, json.loads(path.read_text())))
    return render(request, "core/credits.html", {"groups": groups, "credits": PHOTO_CREDITS})


urlpatterns: list = [
    path("credits", credits, name="credits"),
    path("calendar", calendar, name="calendar"),
    path("search", search, name="search"),
]
