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


def home_events(me, tab: str):
    if tab == "for_you":
        return ev_svc.filter_events(me, ev_svc.EventFilters(for_me=True))
    if tab == "friends":
        ids = connected_ids(me)
        return list(ev_svc.visible_events(me)
                    .filter(Q(created_by_id__in=ids) | Q(rsvps__user_id__in=ids)).distinct())
    return ev_svc.filter_events(me, ev_svc.EventFilters())


def home(request):
    me = request.user
    tab = request.GET.get("tab") if request.GET.get("tab") in dict(TABS) else "all"
    return render(request, "feed/home.html", {
        "greeting_line": f"{greeting()}, {first_name(me.name)}",
        "tab": tab, "tabs": TABS, "empty": EMPTY[tab],
        "cards": card_views(me, home_events(me, tab)),
    })


urlpatterns = [path("", home, name="home")]
