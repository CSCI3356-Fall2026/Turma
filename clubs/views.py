"""Clubs pages.

    /clubs                     directory: search (?q=), category (?category=), Your clubs (?tab=mine)
    /clubs/<id>                club page: about, announcements, who runs it, members (members only)
"""

from dataclasses import dataclass

from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import path

from accounts.models import User

from . import actions
from . import services as svc
from .models import Club, Membership


@dataclass
class Row:
    """A club in a list, with what the viewer can do about it."""

    club: Club
    role: str | None = None
    requested: bool = False

    @property
    def is_member(self) -> bool:
        return self.role is not None


def _rows(me: User, clubs) -> list[Row]:
    clubs = list(clubs)
    roles = dict(
        me.club_memberships.filter(club__in=clubs).values_list("club_id", "role")
    )
    requested = set(me.club_requests.filter(club__in=clubs).values_list("club_id", flat=True))
    return [Row(c, roles.get(c.pk), c.pk in requested) for c in clubs]


def directory(request: HttpRequest) -> HttpResponse:
    me = request.user
    q = " ".join(request.GET.get("q", "").split())[:60]
    category = request.GET.get("category", "")
    if category not in svc.CATEGORIES:
        category = ""
    tab = "mine" if request.GET.get("tab") == "mine" else "all"
    mine = _rows(me, svc.my_clubs(me))
    rows = mine if tab == "mine" else _rows(me, svc.directory(q, category))
    return render(request, "clubs/directory.html", {
        "rows": rows,
        "mine": mine,
        "q": q,
        "category": category,
        "categories": svc.CATEGORIES,
        "tab": tab,
        "filtered": bool(q or category),
    })


def detail(request: HttpRequest, club_id: str) -> HttpResponse:
    me = request.user
    club = get_object_or_404(svc.directory(), pk=club_id)
    mine = svc.membership(me, club)
    row = Row(club, mine.role if mine else None, mine is None and svc.has_requested(me, club))
    people = svc.members(me, club)
    return render(request, "clubs/detail.html", {
        "club": club,
        "r": row,
        "me_officer": bool(mine and mine.is_officer),
        "leaders": [m for m in people if m.role != Membership.MEMBER],
        "people": people if mine else [],
        "announcements": list(club.announcements.select_related("author")[:20]),
    })


urlpatterns = [
    path("clubs", directory, name="clubs"),
    path("clubs/<str:club_id>/join", actions.join),
    path("clubs/<str:club_id>/cancel", actions.cancel),
    path("clubs/<str:club_id>/leave", actions.leave),
    path("clubs/<str:club_id>", detail, name="club"),
]
