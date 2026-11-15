"""Event pages: the list (/events), an event's page (/events/<id>), and the create and edit forms
(/events/new, /events/<id>/edit).

Every rule lives in events/services.py. The forms post to the actions in events/actions.py
(/events/create and /events/<id>/edit), which answer with JSON; static/js/events.js shows field
errors or moves on to the event page.
"""

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import path

from core.clock import now
from core.fmt import et
from core.interests import INTEREST_THEMES

from . import actions
from . import services as svc
from .cards import blurb, card_view, card_views  # noqa: F401  (blurb re-exported for tests)
from .hosting import directory
from .models import CONNECTIONS, MEMBERS, PUBLIC, Event

DT_INPUT = "%Y-%m-%dT%H:%M"  # <input type="datetime-local">


def events_list(request: HttpRequest) -> HttpResponse:
    me = request.user
    filters = svc.EventFilters.from_querydict(request.GET)
    cards = card_views(me, svc.filter_events(me, filters))
    return render(request, "events/list.html", {"cards": cards, "filters": filters})


def event_detail(request: HttpRequest, event_id: str) -> HttpResponse:
    me = request.user
    ev = svc.get_visible(me, event_id)
    if ev is None:
        raise Http404
    return render(request, "events/detail.html", {"c": card_view(me, ev)})


# ---------------------------------------------------------------- create / edit forms

def _visibility_options(can_host: bool) -> list[tuple[str, str, str]]:
    opts = [(PUBLIC, "Everyone at BC", "Any verified BC student can see it."),
            (CONNECTIONS, "My connections", "Only students you’re connected with.")]
    if can_host:
        opts.append((MEMBERS, "Club members", "Only members of the club you post it under."))
    return opts


def _form_ctx(me, ev: Event | None) -> dict:
    hosts = directory().postable_hosts(me)
    if ev is None:
        values = {"title": "", "description": "", "location": "", "start": "", "end": "",
                  "tags": [], "price": "", "price_note": "", "capacity": "", "visibility": PUBLIC,
                  "host": ""}
    else:
        values = {"title": ev.title, "description": ev.description, "location": ev.location,
                  "start": et(ev.start).strftime(DT_INPUT), "end": et(ev.end).strftime(DT_INPUT),
                  "tags": list(ev.interest_tags), "price": "" if ev.is_free else f"{ev.price:g}",
                  "price_note": ev.price_note, "capacity": "" if ev.capacity is None else ev.capacity,
                  "visibility": ev.visibility, "host": ev.host_club_id or ""}
    return {
        "ev": ev, "v": values, "hosts": hosts,
        "can_delete": ev is not None,
        "theme_tags": list(INTEREST_THEMES.items()),
        "visibility_options": _visibility_options(bool(hosts) or (ev is not None and bool(ev.host_club_id))),
        "min_start": et(now()).strftime(DT_INPUT),
        "flyer_url": ev.flyer_url if ev else "",
        "action": f"/events/{ev.pk}/edit" if ev else "/events/create",
    }


def new_event(request: HttpRequest) -> HttpResponse:
    return render(request, "events/form.html", _form_ctx(request.user, None))


def edit_event(request: HttpRequest, event_id: str) -> HttpResponse:
    """GET: the edit form. POST: the edit action (same URL, so the backend route is unchanged)."""
    if request.method == "POST":
        return actions.edit(request, event_id)
    me = request.user
    ev = svc.get_visible(me, event_id)
    if ev is None or not svc.can_manage(me, ev):
        raise Http404
    return render(request, "events/form.html", _form_ctx(me, ev))


urlpatterns = [
    path("events", events_list, name="events"),
    path("events/new", new_event, name="event_new"),
    path("events/<str:event_id>", event_detail, name="event"),
]
