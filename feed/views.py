"""Home: the feed of upcoming events.

Student posts were retired from the interface on 2026-11-15 (Home shows only events). The Post and
PostComment models, their admin and their data are kept, so nothing stored is lost; see
feed/models.py.
"""

from django.db.models import Q
from django.shortcuts import render
from django.urls import path

from accounts.services import connected_ids
from core.fmt import first_name, greeting
from events import services as ev_svc
from events.cards import card_views

TABS = [("all", "All"), ("for_you", "For you"), ("friends", "Friends")]
EMPTY = {
    "all": ("No upcoming events yet", "Be the first to post something happening at BC."),
    "for_you": ("Nothing matches your interests yet", "Add more interests to your profile, or check All."),
    "friends": ("Your connections haven’t RSVP’d to anything yet", "Events your connections post or RSVP to show up here."),
}


def home_events(me, tab: str, filters=None):
    filters = filters or ev_svc.EventFilters()
    if tab == "for_you":
        filters.for_me = True
    events = ev_svc.filter_events(me, filters)
    if tab == "friends":
        ids = connected_ids(me)
        friend_events = set(ev_svc.visible_events(me).filter(Q(created_by_id__in=ids) | Q(rsvps__user_id__in=ids)).values_list("pk", flat=True))
        return [event for event in events if event.pk in friend_events]
    return events


def home(request):
    me = request.user
    tab = request.GET.get("tab") if request.GET.get("tab") in dict(TABS) else "all"
    filters = ev_svc.EventFilters.from_querydict(request.GET)
    return render(request, "feed/home.html", {
        "greeting_line": f"{greeting()}, {first_name(me.name)}",
        "tab": tab, "tabs": TABS, "empty": ("No matching events", "Try changing your filters.") if filters.active else EMPTY[tab],
        "cards": card_views(me, home_events(me, tab, filters)), "filters": filters,
    })


urlpatterns = [path("", home, name="home")]
