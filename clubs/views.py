"""Clubs pages.

    /clubs                     directory: search (?q=), category (?category=), Your clubs (?tab=mine)
"""

from dataclasses import dataclass

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import path

from accounts.models import User

from . import services as svc
from .models import Club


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


urlpatterns = [
    path("clubs", directory, name="clubs"),
]
