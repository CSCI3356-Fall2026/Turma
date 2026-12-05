"""Dashboard pages. Both take ?range=…&from=…&to=…&compare=… (see analytics/periods.py).

/dashboard               your activity: events you went to and hosted (?tab=attending|hosting),
                         filtered by ?club= ?tag= and (Hosting) ?event=
/clubs/<id>/insights     a club's members and events, for its officers and president only
                         (?tab=members|events), filtered by ?event= ?year= ?interest=; anyone else
                         gets a 404, as with Manage members. See analytics/filters.py.
"""

from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.urls import path

from clubs import services as clubs
from clubs.models import Club
from core.fmt import today

from . import club_stats
from .club_stats import MIN_GROUP, PeopleFilter, club_dashboard, club_event_rows
from .filters import PERSONAL, Filter, event_filter, interest_filter, pick, year_filter
from .periods import parse_range
from .user_stats import UserFilter, club_options, earliest_day, hosted_options, user_dashboard

TABS = ("attending", "hosting")
CLUB_TABS = ("members", "events")


def _tab(request, tabs) -> str:
    return request.GET.get("tab") if request.GET.get("tab") in tabs else tabs[0]


def my_dashboard(request):
    me = request.user
    sel = parse_range(request.GET, earliest=earliest_day(me))
    tab = _tab(request, TABS)
    clubs_ = [(PERSONAL, "Personal events (no club)")] + club_options(me)
    club = Filter("club", "Club", pick(request.GET, "club", {v for v, _ in clubs_}), clubs_, all_text="All clubs")
    tag = interest_filter(request.GET, "tag", "Interest")
    event = event_filter(request.GET, hosted_options(me, sel, UserFilter(club.value, tag.value)), "Your event")
    event.note = "Your event applies to Hosting."
    f = UserFilter(club.value, tag.value, event.value)
    return render(request, "analytics/me.html", {
        "d": user_dashboard(me, sel, f), "sel": sel, "tab": tab, "keep": {"tab": tab}, "today": today(),
        "filters": [club, tag, event],
    })


def club_insights(request, club_id: str):
    club = get_object_or_404(Club, pk=club_id)
    mine = clubs.membership(request.user, club)
    if mine is None or not mine.is_officer:
        raise Http404
    sel = parse_range(request.GET, earliest=club_stats.earliest_day(club))
    tab = _tab(request, CLUB_TABS)
    events = sorted(club_event_rows(club, sel.period), key=lambda e: e["start"], reverse=True)
    event = event_filter(request.GET, events)
    event.note = "Event applies to the Events tab."
    year, interest = year_filter(request.GET), interest_filter(request.GET, "interest", "Interest")
    people = PeopleFilter(year.value, interest.value)
    return render(request, "analytics/club.html", {
        "club": club, "d": club_dashboard(club, sel, event_id=event.value, people=people), "sel": sel,
        "tab": tab, "keep": {"tab": tab}, "today": today(), "min_group": MIN_GROUP,
        "filters": [event, year, interest], "people": people,
    })


urlpatterns = [
    path("dashboard", my_dashboard, name="my_dashboard"),
    path("clubs/<str:club_id>/insights", club_insights, name="club_insights"),
]
