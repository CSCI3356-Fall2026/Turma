"""Club pages (GET) and the forms behind them. Backend only: each view builds the context for its page.

    /clubs                     directory: search (?q=), category (?category=), Your clubs (?tab=mine)
    /clubs/new                 start a club (GET form options, POST create → the new club)
    /clubs/<id>                club page: about, announcements, who runs it, members (members only)
    /clubs/<id>/edit           officers: edit details (GET current values, POST save)
    /clubs/<id>/manage         officers: requests to join and the member list with roles

Templates belong to the Clubs frontend. Each view names its template (clubs/directory.html and so
on). Until that file exists, or with ?format=json, the same context comes back as JSON, so the
backend can be used and tested on its own. The templates get the model objects listed in each view.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from django.contrib import messages
from django.db.models import Model
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.template import TemplateDoesNotExist
from django.template.loader import get_template
from django.urls import path

from accounts.models import User
from accounts.services import ServiceError
from core.http import done, is_ajax

from . import actions
from . import services as svc
from .models import Announcement, Club, JoinRequest, Membership


@dataclass
class Row:
    """A club in a list, with what the viewer can do about it."""

    club: Club
    role: str | None = None  # my role, or None if I'm not in it
    requested: bool = False  # I asked to join and an officer hasn't answered yet

    @property
    def is_member(self) -> bool:
        return self.role is not None


def _rows(me: User, clubs) -> list[Row]:
    clubs = list(clubs)
    roles = dict(me.club_memberships.filter(club__in=clubs).values_list("club_id", "role"))
    requested = set(me.club_requests.filter(club__in=clubs).values_list("club_id", flat=True))
    return [Row(c, roles.get(c.pk), c.pk in requested) for c in clubs]


# ---------------------------------------------------------------- JSON until the templates exist

def _json(v: Any) -> Any:
    if isinstance(v, Row):
        return {**_json(v.club), "my_role": v.role, "requested": v.requested}
    if isinstance(v, Club):
        return {
            "id": v.pk, "url": f"/clubs/{v.pk}", "name": v.name, "initials": v.initials, "color": v.color,
            "category": v.category, "description": v.description, "meets": v.meets, "privacy": v.privacy,
            "needs_approval": v.needs_approval, "member_count": getattr(v, "member_count", None),
        }
    if isinstance(v, User):
        return {"id": v.pk, "url": f"/u/{v.pk}", "name": v.name, "name_year": v.name_year, "initials": v.initials}
    if isinstance(v, Membership):
        return {"user": _json(v.user), "role": v.role, "title": v.title, "joined_at": _json(v.joined_at)}
    if isinstance(v, JoinRequest):
        return {"id": v.pk, "user": _json(v.user), "created_at": _json(v.created_at)}
    if isinstance(v, Announcement):
        return {"id": v.pk, "author": _json(v.author) if v.author else None, "text": v.text,
                "created_at": _json(v.created_at)}
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: _json(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json(x) for x in v]
    if isinstance(v, Model):
        return str(v)
    return v


def _page(request: HttpRequest, template: str, ctx: dict, status: int = 200) -> HttpResponse:
    if request.GET.get("format") != "json":
        try:
            get_template(template)
        except TemplateDoesNotExist:
            pass
        else:
            return render(request, template, ctx, status=status)
    return JsonResponse({"template": template, **_json(ctx)}, status=status)


# ---------------------------------------------------------------- pages

def directory(request: HttpRequest) -> HttpResponse:
    """rows: [Row] (directory or, with ?tab=mine, my clubs) · mine: [Row] · q · category ·
    categories · tab ("all" | "mine") · filtered (a search or category is applied)."""
    me = request.user
    q = " ".join(request.GET.get("q", "").split())[:60]
    category = request.GET.get("category", "")
    if category not in svc.CATEGORIES:
        category = ""
    tab = "mine" if request.GET.get("tab") == "mine" else "all"
    mine = _rows(me, svc.my_clubs(me))
    rows = mine if tab == "mine" else _rows(me, svc.directory(q, category))
    return _page(request, "clubs/directory.html", {
        "rows": rows,
        "mine": mine,
        "q": q,
        "category": category,
        "categories": svc.CATEGORIES,
        "tab": tab,
        "filtered": bool(q or category),
    })


def detail(request: HttpRequest, club_id: str) -> HttpResponse:
    """club (with member_count) · r: Row for me · me_officer · waiting (requests, officers only) ·
    leaders: [Membership] president first, shown to everyone · people: [Membership] everyone,
    members only (empty otherwise) · announcements: [Announcement] newest first."""
    me = request.user
    club = get_object_or_404(svc.directory(), pk=club_id)
    mine = svc.membership(me, club)
    row = Row(club, mine.role if mine else None, mine is None and svc.has_requested(me, club))
    people = svc.members(me, club)
    return _page(request, "clubs/detail.html", {
        "club": club,
        "r": row,
        "me_officer": bool(mine and mine.is_officer),
        "waiting": club.join_requests.count() if mine and mine.is_officer else 0,
        "announcement_max": svc.ANNOUNCEMENT_MAX,
        "leaders": [m for m in people if m.role != Membership.MEMBER],
        "people": people if mine else [],
        "announcements": list(club.announcements.select_related("author")[:20]),
    })


def manage(request: HttpRequest, club_id: str) -> HttpResponse:
    """Officers only (404 for everyone else). club · requests: [JoinRequest] oldest first ·
    people: [Membership] · me_president (may change roles and remove officers) · title_max."""
    me = request.user
    club = get_object_or_404(svc.directory(), pk=club_id)
    mine = svc.membership(me, club)
    if mine is None or not mine.is_officer:
        raise Http404
    return _page(request, "clubs/manage.html", {
        "club": club,
        "requests": list(svc.pending_requests(club)),
        "people": svc.members(me, club),
        "me_president": mine.role == Membership.PRESIDENT,
        "title_max": svc.TITLE_MAX,
    })


# ---------------------------------------------------------------- start and edit (one form)

FIELDS = ("name", "category", "description", "meets", "privacy")


def _form_page(request: HttpRequest, club: Club | None, values: dict, error: str = "") -> HttpResponse:
    """club (None when starting one) · v: field values · error · categories · limits · is_president."""
    if error and is_ajax(request):
        return done(request, error=error)
    return _page(request, "clubs/form.html", {
        "club": club,
        "v": values,
        "error": error,
        "categories": svc.CATEGORIES,
        "limits": {"name": svc.NAME_MAX, "description": svc.DESCRIPTION_MAX, "meets": svc.MEETS_MAX},
        "is_president": bool(club and svc.is_president(request.user, club)),
    }, status=400 if error else 200)


def _saved(request: HttpRequest, club: Club, toast: str) -> HttpResponse:
    if is_ajax(request):
        return done(request, toast=toast, redirect=f"/clubs/{club.pk}", club=club.pk)
    messages.success(request, toast)
    return HttpResponseRedirect(f"/clubs/{club.pk}")


def new(request: HttpRequest) -> HttpResponse:
    if request.method != "POST":
        return _form_page(request, None, {"privacy": Club.OPEN})
    values = {k: request.POST.get(k, "") for k in FIELDS}
    try:
        club = svc.create_club(request.user, **values)
    except ServiceError as e:
        return _form_page(request, None, values, str(e))
    return _saved(request, club, f"{club.name} is live. You’re its president.")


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
    return _saved(request, club, "Club details saved")


urlpatterns = [
    path("clubs", directory, name="clubs"),
    path("clubs/new", new, name="club_new"),
    path("clubs/<str:club_id>/edit", edit, name="club_edit"),
    path("clubs/<str:club_id>/delete", actions.delete),
    path("clubs/<str:club_id>/manage", manage, name="club_manage"),
    path("clubs/<str:club_id>/join", actions.join),
    path("clubs/<str:club_id>/cancel", actions.cancel),
    path("clubs/<str:club_id>/leave", actions.leave),
    path("clubs/<str:club_id>/requests/<int:request_id>/approve", actions.approve),
    path("clubs/<str:club_id>/requests/<int:request_id>/decline", actions.decline),
    path("clubs/<str:club_id>/members/<str:user_id>/remove", actions.remove),
    path("clubs/<str:club_id>/members/<str:user_id>/role", actions.role),
    path("clubs/<str:club_id>/members/<str:user_id>/president", actions.president),
    path("clubs/<str:club_id>/announcements", actions.announce),
    path("clubs/<str:club_id>/announcements/<int:announcement_id>/delete", actions.unannounce),
    path("clubs/<str:club_id>", detail, name="club"),
]
