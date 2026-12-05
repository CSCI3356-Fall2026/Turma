"""Home: the feed of upcoming events, or (?past=1) of events that ended in the last 30 days.

Student posts were retired from the interface on 2026-11-15 (Home shows only events). The Post and
PostComment models, their admin and their data are kept, so nothing stored is lost; see
feed/models.py.
"""

from django.db.models import Q
from django.shortcuts import render
from django.urls import path

from accounts.services import connected_ids, suggest_people
from core.fmt import first_name, greeting
from events import services as ev_svc
from events.cards import card_views
from events.models import Event

from .recommendations import RECOMMENDATION_LIMIT, popular_clubs, recommended_clubs, recommended_events

TABS = [("all", "All"), ("for_you", "For you"), ("friends", "Friends")]
EMPTY = {
    "all": ("No upcoming events yet", "Be the first to post something happening at BC."),
    "for_you": ("Nothing matches your interests yet", "Add more interests to your profile, or check All."),
    "friends": ("Your connections haven’t RSVP’d to anything yet", "Events your connections post or RSVP to show up here."),
}
EMPTY_PAST = {
    "all": ("No past events", "Events that ended in the last 30 days show up here."),
    "for_you": ("No past events match your interests", "Events from the last 30 days that share your interests show up here."),
    "friends": ("Nothing from your connections lately", "Events from the last 30 days that your connections posted or RSVP’d to show up here."),
}


def home_events(me, tab: str, filters=None):
    filters = filters or ev_svc.EventFilters()
    if tab == "for_you":
        filters.for_me = True
    events = ev_svc.filter_events(me, filters)
    if tab == "friends":
        ids = connected_ids(me)
        # Scoped to the listed events: past events are kept forever, so an unscoped query grows.
        friend_events = set(Event.objects.filter(pk__in=[event.pk for event in events]).filter(Q(created_by_id__in=ids) | Q(rsvps__user_id__in=ids)).values_list("pk", flat=True))
        return [event for event in events if event.pk in friend_events]
    return events


def when_links(request) -> dict:
    """The Upcoming / Past toggle: this page's URL with ?past=1 removed or added (tab and filters kept)."""
    qd = request.GET.copy()
    qd.pop("past", None)
    upcoming = qd.urlencode()
    qd["past"] = "1"
    return {"upcoming": f"{request.path}?{upcoming}" if upcoming else request.path, "past": f"{request.path}?{qd.urlencode()}"}


def home(request):
    me = request.user
    tab = request.GET.get("tab") if request.GET.get("tab") in dict(TABS) else "all"
    filters = ev_svc.EventFilters.from_querydict(request.GET)
    empty = (EMPTY_PAST if filters.past else EMPTY)[tab]
    show_recommendations = tab == "for_you" and not filters.past and not filters.active
    events = recommended_events(me) if show_recommendations else home_events(me, tab, filters)
    return render(request, "feed/home.html", {
        "greeting_line": f"{greeting()}, {first_name(me.name)}",
        "tab": tab, "tabs": TABS, "empty": ("No matching events", "Try changing your filters.") if filters.active else empty,
        "cards": card_views(me, events), "filters": filters,
        "show_recommendations": show_recommendations,
        "recommended_clubs": recommended_clubs(me) if show_recommendations else [],
        "popular_clubs": popular_clubs(me) if tab == "all" and not filters.past and not filters.active else [],
        "suggested_people": suggest_people(me, limit=RECOMMENDATION_LIMIT) if show_recommendations else [],
        "past_view": filters.past, "when_links": when_links(request), "keep": "past=1" if filters.past else "",
    })


urlpatterns = [path("", home, name="home")]
