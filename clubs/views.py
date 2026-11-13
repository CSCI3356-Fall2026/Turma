"""Clubs pages.

    /clubs                     directory: search (?q=), category (?category=), Your clubs (?tab=mine)
    /clubs/new                 start a club (GET form, POST create → the new club)
    /clubs/<id>                club page: about, announcements, who runs it, members (members only)
    /clubs/<id>/edit           officers: edit details (GET form, POST save); the president can delete
    /clubs/<id>/manage         officers: requests to join and the member list with role controls
"""

from dataclasses import dataclass

from django.contrib import messages
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import path

from accounts.models import User
from accounts.services import ServiceError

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
        "waiting": club.join_requests.count() if mine and mine.is_officer else 0,
        "announcement_max": svc.ANNOUNCEMENT_MAX,
        "leaders": [m for m in people if m.role != Membership.MEMBER],
        "people": people if mine else [],
        "announcements": list(club.announcements.select_related("author")[:20]),
    })


FIELDS = ("name", "category", "description", "meets", "privacy")


def _form_page(request: HttpRequest, club: Club | None, values: dict, error: str = "") -> HttpResponse:
    return render(request, "clubs/form.html", {
        "club": club,
        "v": values,
        "error": error,
        "categories": svc.CATEGORIES,
        "limits": {"name": svc.NAME_MAX, "description": svc.DESCRIPTION_MAX, "meets": svc.MEETS_MAX},
        "is_president": bool(club and svc.is_president(request.user, club)),
    }, status=400 if error else 200)


def new(request: HttpRequest) -> HttpResponse:
    if request.method != "POST":
        return _form_page(request, None, {"privacy": Club.OPEN})
    values = {k: request.POST.get(k, "") for k in FIELDS}
    try:
        club = svc.create_club(request.user, **values)
    except ServiceError as e:
        return _form_page(request, None, values, str(e))
    messages.success(request, f"{club.name} is live. You’re its president.")
    return HttpResponseRedirect(f"/clubs/{club.pk}")


def edit(request: HttpRequest, club_id: str) -> HttpResponse:
    club = get_object_or_404(Club, pk=club_id)
    if not svc.is_officer(request.user, club):
        raise Http404
    if request.method != "POST":
        return _form_page(request, club, {k: getattr(club, k) for k in FIELDS})
    values = {k: request.POST.get(k, "") for k in FIELDS}
    try:
        svc.update_club(request.user, club, **values)
    except ServiceError as e:
        return _form_page(request, club, values, str(e))
    messages.success(request, "Club details saved")
    return HttpResponseRedirect(f"/clubs/{club.pk}")


def manage(request: HttpRequest, club_id: str) -> HttpResponse:
    me = request.user
    club = get_object_or_404(svc.directory(), pk=club_id)
    mine = svc.membership(me, club)
    if mine is None or not mine.is_officer:
        raise Http404
    return render(request, "clubs/manage.html", {
        "club": club,
        "requests": list(svc.pending_requests(club)),
        "people": svc.members(me, club),
        "me_president": mine.role == Membership.PRESIDENT,
        "title_max": svc.TITLE_MAX,
    })


urlpatterns = [
    path("clubs", directory, name="clubs"),
    path("clubs/new", new, name="club_new"),
    path("clubs/<str:club_id>/edit", edit, name="club_edit"),
    path("clubs/<str:club_id>/delete", actions.delete),
    path("clubs/<str:club_id>/manage", manage, name="club_manage"),
    path("clubs/<str:club_id>/requests/<int:request_id>/approve", actions.approve),
    path("clubs/<str:club_id>/requests/<int:request_id>/decline", actions.decline),
    path("clubs/<str:club_id>/members/<str:user_id>/remove", actions.remove),
    path("clubs/<str:club_id>/members/<str:user_id>/role", actions.role),
    path("clubs/<str:club_id>/members/<str:user_id>/president", actions.president),
    path("clubs/<str:club_id>/announcements", actions.announce),
    path("clubs/<str:club_id>/announcements/<int:announcement_id>/delete", actions.unannounce),
    path("clubs/<str:club_id>/join", actions.join),
    path("clubs/<str:club_id>/cancel", actions.cancel),
    path("clubs/<str:club_id>/leave", actions.leave),
    path("clubs/<str:club_id>", detail, name="club"),
]
