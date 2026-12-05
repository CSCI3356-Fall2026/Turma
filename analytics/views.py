"""Dashboard pages. Both take ?range=…&from=…&to=…&compare=… (see analytics/periods.py).

/dashboard               your activity: events you went to and hosted (?tab=attending|hosting)
/clubs/<id>/insights     a club's members and events, for its officers and president only
                         (?tab=members|events); anyone else gets a 404, as with Manage members.
"""

from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.urls import path

from clubs import services as clubs
from clubs.models import Club
from core.fmt import today

from . import club_stats
from .club_stats import MIN_GROUP, club_dashboard
from .periods import parse_range
from .user_stats import earliest_day, user_dashboard

TABS = ("attending", "hosting")
CLUB_TABS = ("members", "events")


def _tab(request, tabs) -> str:
    return request.GET.get("tab") if request.GET.get("tab") in tabs else tabs[0]


def my_dashboard(request):
    me = request.user
    sel = parse_range(request.GET, earliest=earliest_day(me))
    tab = _tab(request, TABS)
    return render(request, "analytics/me.html", {
        "d": user_dashboard(me, sel), "sel": sel, "tab": tab, "keep": {"tab": tab}, "today": today(),
    })


def club_insights(request, club_id: str):
    club = get_object_or_404(Club, pk=club_id)
    mine = clubs.membership(request.user, club)
    if mine is None or not mine.is_officer:
        raise Http404
    sel = parse_range(request.GET, earliest=club_stats.earliest_day(club))
    tab = _tab(request, CLUB_TABS)
    return render(request, "analytics/club.html", {
        "club": club, "d": club_dashboard(club, sel), "sel": sel, "tab": tab, "keep": {"tab": tab},
        "today": today(), "min_group": MIN_GROUP,
    })


urlpatterns = [
    path("dashboard", my_dashboard, name="my_dashboard"),
    path("clubs/<str:club_id>/insights", club_insights, name="club_insights"),
]
