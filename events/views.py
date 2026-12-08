"""Event pages: My Events (/events), the Calendar (/calendar), an event's page (/events/<id>), and
the create and edit forms (/events/new, /events/<id>/edit). The Home feed of events lives in
feed/views.py.

Every rule lives in events/services.py. The forms post to the actions in events/actions.py
(/events/create and /events/<id>/edit), which answer with JSON. The forms normally open as an
overlay: static/js/events.js fetches them with ?overlay=1 and shows the bare form.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import quote_plus

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import path

from core.clock import now
from core.fmt import MONTHS_LONG, et, today
from core.interests import INTERESTS

from . import actions
from . import calendar as cal
from . import services as svc
from .cards import blurb, card_view, card_views, host_initials  # noqa: F401  (blurb re-exported for tests)
from .hosting import directory
from .models import CONNECTIONS, MEMBERS, PUBLIC, Event

# Shown under "Popular" until enough events exist to rank tags by use.
DEFAULT_POPULAR = ["Social Events", "Music", "Sports", "Food & Cooking", "Parties", "Coding",
                   "Volunteering", "Fitness", "Art", "Board Games"]
POPULAR_COUNT = 10
RECENT_COUNT = 6
DEFAULT_LENGTH = timedelta(hours=1)

MY_TABS = [("going", "Going"), ("waitlist", "Waitlist"), ("hosting", "Hosting"), ("past", "Past")]


def my_events(request: HttpRequest) -> HttpResponse:
    """My Events: what you’re going to, waiting on, or hosting, and (Past) what you went to or
    hosted in the last 30 days."""
    me = request.user
    tab = request.GET.get("tab") if request.GET.get("tab") in dict(MY_TABS) else "going"
    events = svc.filter_events(me, svc.EventFilters(mine=tab))
    empty = {
        "going": ("Nothing on your calendar yet", "Events you RSVP to show up here."),
        "waitlist": ("You’re not on any waitlists", "When a full event opens a seat, you move up automatically."),
        "hosting": ("You’re not hosting anything", "Post an event and it shows up here."),
        "past": ("No past events", "Events you went to or hosted show up here for 30 days after they end."),
    }[tab]
    return render(request, "events/list.html", {
        "cards": card_views(me, events), "tab": tab, "tabs": MY_TABS, "empty": empty, "past_view": tab == "past",
    })


def calendar_page(request: HttpRequest) -> HttpResponse:
    """Calendar: a month grid (?date=YYYY-MM-DD picks the day and its month; today by default) and
    that day's events, yours first, then everything else you can see. Looks back 30 days at most,
    the time events are kept (events/calendar.py)."""
    me = request.user
    day = cal.parse_day(request.GET.get("date"))
    yours, others = cal.day_agenda(me, day)
    return render(request, "events/calendar.html", {
        "month": cal.month_grid(me, day, selected=day), "weekdays": cal.WEEKDAY_LABELS,
        "day": day, "day_label": f"{day:%A}, {MONTHS_LONG[day.month - 1]} {day.day}",
        "is_today": day == today(), "is_past_day": day < today(), "today_iso": today().isoformat(),
        "your_cards": card_views(me, yours), "other_cards": card_views(me, others),
    })


def event_detail(request: HttpRequest, event_id: str) -> HttpResponse:
    me = request.user
    ev = svc.get_visible(me, event_id)
    if ev is None:
        raise Http404
    guests = svc.guest_list(me, ev)
    return render(request, "events/detail.html", {
        "c": card_view(me, ev), "guests": guests,
        "attendance": None if guests else svc.attendance(me, ev),
        "map_url": map_url(ev.location),
    })


def map_url(location: str) -> str:
    """A Google Maps search for the event's location, near campus."""
    return "https://www.google.com/maps/search/?api=1&query=" + quote_plus(f"{location} near Boston College")


# ---------------------------------------------------------------- create / edit forms

def popular_tags(limit: int = POPULAR_COUNT, exclude=()) -> list[str]:
    """The most used event tags, topped up from DEFAULT_POPULAR."""
    counts = Counter(t for tags in Event.objects.values_list("interest_tags", flat=True) for t in tags or [])
    ranked = [t for t, _ in counts.most_common() if t in INTERESTS]
    out: list[str] = []
    for t in ranked + DEFAULT_POPULAR + INTERESTS:
        if t not in out and t not in exclude:
            out.append(t)
        if len(out) == limit:
            break
    return out


def recent_tags(me, limit: int = RECENT_COUNT) -> list[str]:
    """Tags from the events this student posted most recently."""
    out: list[str] = []
    for tags in Event.objects.filter(created_by=me).order_by("-created_at").values_list("interest_tags", flat=True)[:20]:
        for t in tags or []:
            if t in INTERESTS and t not in out:
                out.append(t)
    return out[:limit]


def _visibility_options(can_host: bool) -> list[tuple[str, str, str]]:
    opts = [(PUBLIC, "Everyone at BC", "Any verified BC student can see it."),
            (CONNECTIONS, "My connections", "Only students you’re connected with.")]
    if can_host:
        opts.append((MEMBERS, "Club members", "Only members of the club you post it as."))
    return opts


@dataclass(frozen=True)
class HostChoice:
    """A club in the form's "Post as" choice."""

    id: str
    name: str

    @property
    def initials(self) -> str:
        return host_initials(self.name)


def _host_choices(me, ev: Event | None) -> list[HostChoice]:
    """Clubs `me` can post as (officers and presidents). When editing, the event's current club
    stays listed even if `me` can't pick it any more, so saving never changes the host by accident."""
    hosts = [HostChoice(h.id, h.name) for h in directory().postable_hosts(me)]
    if ev is not None and ev.host_club_id and ev.host_club_id not in {h.id for h in hosts}:
        hosts.append(HostChoice(ev.host_club_id, directory().club_name(ev.host_club_id) or "Current club"))
    return hosts


def _default_start():
    """The next whole hour; 7pm instead when that's after 10:30pm (tomorrow) or before 7am."""
    t = et(now()).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    if t.hour >= 23 or t.hour < 7:
        t = (t + timedelta(days=1 if t.hour >= 23 else 0)).replace(hour=19)
    return t


def _form_ctx(me, ev: Event | None, p: str) -> dict:
    hosts = _host_choices(me, ev)
    start = et(ev.start) if ev else _default_start()
    end = et(ev.end) if ev else start + DEFAULT_LENGTH
    today = et(now()).date()
    if ev is None:
        values = {"title": "", "description": "", "location": "", "tags": [], "price": "",
                  "price_note": "", "capacity": "", "visibility": PUBLIC, "host": ""}
    else:
        values = {"title": ev.title, "description": ev.description, "location": ev.location,
                  "tags": list(ev.interest_tags), "price": "" if ev.is_free else f"{ev.price:g}",
                  "price_note": ev.price_note, "capacity": "" if ev.capacity is None else ev.capacity,
                  "visibility": ev.visibility, "host": ev.host_club_id or ""}
    recent = recent_tags(me)
    return {
        "ev": ev, "v": values, "hosts": hosts, "p": p,
        "can_delete": ev is not None,
        # When: native date, start time and optional end time fields (1 hour long by default).
        "start_value": start.strftime("%Y-%m-%dT%H:%M"),
        "end_value": end.strftime("%Y-%m-%dT%H:%M"),
        "has_end": ev is not None and (end - start) != DEFAULT_LENGTH,
        "date_min": min(today, start.date()).isoformat(),
        "today": today.isoformat(),
        # Tags: recently used, popular, and search over the rest.
        "recent_tags": recent,
        "popular_tags": popular_tags(exclude=recent),
        "all_tags": INTERESTS,
        "visibility_options": _visibility_options(bool(hosts)),
        "flyer_url": ev.flyer_url if ev else "",
        "action": f"/events/{ev.pk}/edit" if ev else "/events/create",
    }


def _form_response(request: HttpRequest, ev: Event | None) -> HttpResponse:
    overlay = request.GET.get("overlay") == "1"
    ctx = _form_ctx(request.user, ev, "ov" if overlay else "pg")
    # /events/new?club=<id> (from a club page) starts as that club, if you can post as it.
    club = request.GET.get("club", "")
    if ev is None and club and club in {h.id for h in ctx["hosts"]}:
        ctx["v"]["host"] = club
    return render(request, "events/_form.html" if overlay else "events/form.html", ctx)


def new_event(request: HttpRequest) -> HttpResponse:
    return _form_response(request, None)


def edit_event(request: HttpRequest, event_id: str) -> HttpResponse:
    """GET: the edit form. POST: the edit action (same URL, so the backend route is unchanged)."""
    if request.method == "POST":
        return actions.edit(request, event_id)
    me = request.user
    ev = svc.get_visible(me, event_id)
    if ev is None or not svc.can_manage(me, ev):
        raise Http404
    return _form_response(request, ev)


urlpatterns = [
    path("events", my_events, name="events"),
    path("calendar", calendar_page, name="calendar"),
    path("events/new", new_event, name="event_new"),
    path("events/<str:event_id>", event_detail, name="event"),
]
