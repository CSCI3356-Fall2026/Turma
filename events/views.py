"""Event pages: the events list (/events) and an event's own page (/events/<id>).

Every rule lives in events/services.py. These views only gather a viewer's EventCard for each
event and add the display text the card template needs.
"""

import re
from dataclasses import dataclass

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.urls import path

from core.fmt import MONTHS, WEEKDAYS, et, range_text

from . import services as svc
from .models import Event

DEFAULT_BANNER = "img/landing/gasson-day.jpg"
BLURB_MAX = 78  # characters; keeps every card's description to two lines
_FIRST_SENTENCE = re.compile(r"^.*?[.!?](?=\s|$)", re.S)


def blurb(text: str, limit: int = BLURB_MAX) -> tuple[str, bool]:
    """The description cut after its first sentence (and at most `limit` characters, on a word
    boundary). Returns (text, was_cut)."""
    text = " ".join((text or "").split())
    if not text:
        return "", False
    m = _FIRST_SENTENCE.match(text)
    short = m.group(0) if m else text
    if len(short) > limit:
        short = short[:limit].rsplit(" ", 1)[0]
    if len(short) < len(text):
        return short.rstrip(".,;:!?") + "…", True
    return short, False


def host_url(me, ev: Event) -> str:
    """Where the organisation line links: the club's page when the event is posted under a club,
    else the student who posted it."""
    if ev.host_club_id:
        return f"/clubs/{ev.host_club_id}"
    return "/profile" if ev.created_by_id == me.pk else f"/u/{ev.created_by_id}"


def host_initials(name: str) -> str:
    words = [w for w in name.split() if w[:1].isalnum()]
    caps = [w for w in words if w[0].isupper()] or words
    return "".join(w[0] for w in caps[:2]).upper()


@dataclass
class CardView:
    """One event as the card shows it to one viewer."""

    card: svc.EventCard
    banner: str
    banner_alt: str
    dow: str          # "THU"
    day: str          # "19"
    full_date: str    # "Thursday, Nov 19"
    time: str         # "9–11pm"
    blurb: str
    blurb_cut: bool
    count: str        # "18/30 going" or "42 going"
    host_url: str
    host_initials: str

    @property
    def event(self) -> Event:
        return self.card.event


def card_view(me, ev: Event) -> CardView:
    c = svc.card(me, ev)
    start = et(ev.start)
    text, cut = blurb(ev.description)
    count = f"{c.going}/{ev.capacity} going" if ev.capacity is not None else f"{c.going} going"
    return CardView(
        card=c,
        banner=ev.flyer_url or static(DEFAULT_BANNER),
        banner_alt=f"Flyer for {ev.title}" if ev.flyer_url else "Gasson Hall, Boston College",
        dow=WEEKDAYS[start.weekday()].upper(),
        day=str(start.day),
        full_date=f"{start.strftime('%A')}, {MONTHS[start.month - 1]} {start.day}",
        time=range_text(ev.start, ev.end),
        blurb=text,
        blurb_cut=cut,
        count=count,
        host_url=host_url(me, ev),
        host_initials=host_initials(c.host_name),
    )


def events_list(request: HttpRequest) -> HttpResponse:
    me = request.user
    filters = svc.EventFilters.from_querydict(request.GET)
    cards = [card_view(me, ev) for ev in svc.filter_events(me, filters)]
    return render(request, "events/list.html", {"cards": cards, "filters": filters})


def event_detail(request: HttpRequest, event_id: str) -> HttpResponse:
    me = request.user
    ev = svc.get_visible(me, event_id)
    if ev is None:
        raise Http404
    return render(request, "events/detail.html", {"c": card_view(me, ev)})


urlpatterns = [
    path("events", events_list, name="events"),
    path("events/<str:event_id>", event_detail, name="event"),
]
