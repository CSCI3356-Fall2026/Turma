"""Clubs pages.

    /clubs                     directory: search (?q=), category (?category=), Your clubs (?tab=mine)
    /clubs/new                 start a club (GET form, POST create → the new club)
    /clubs/<id>                club page: about, announcements, who runs it, members (members only)
    /clubs/<id>/edit           officers: edit details (GET form, POST save); the president can delete
    /clubs/<id>/manage         officers: requests to join and the member list with role controls
    /clubs/<id>/photo          officers: upload or remove the club's profile photo (POST, AJAX)
"""

import os
import uuid
from dataclasses import dataclass

from django.contrib import messages
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import path
from django.views.decorators.http import require_POST

from accounts.models import User
from accounts.services import ServiceError, blocked_ids
from core.clock import now
from . import actions
from . import services as svc
from .models import Club, ClubMessage, Membership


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
    from events.services import events_for_club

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
        "others": [m for m in people if m.role == Membership.MEMBER] if mine else [],
        "announcements": list(club.announcements.select_related("author")[:20]),
        "club_events": events_for_club(me, club.pk),
    })


def chat(request: HttpRequest, club_id: str) -> HttpResponse:
    club = get_object_or_404(Club, pk=club_id)
    if not svc.is_member(request.user, club):
        raise Http404
    error = ""
    if request.method == "POST":
        text = request.POST.get("text", "").strip()
        if not text or len(text) > 2000:
            error = "Enter a message of up to 2000 characters."
        else:
            ClubMessage.objects.create(club=club, sender=request.user, text=text)
            return HttpResponseRedirect(f"/clubs/{club.pk}/chat")
    elif request.method != "GET":
        return HttpResponse(status=405)
    club.memberships.filter(user=request.user).update(chat_read_at=now())
    chat_messages = club.chat_messages.exclude(sender_id__in=blocked_ids(request.user)).select_related("sender")
    return render(request, "clubs/chat.html", {"club": club, "chat_messages": chat_messages, "error": error}, status=400 if error else 200)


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


@require_POST
def photo(request: HttpRequest, club_id: str) -> JsonResponse:
    """Upload or remove a club's profile photo. Officers only. Expects a multipart POST."""
    club = get_object_or_404(Club, pk=club_id)
    if not svc.is_officer(request.user, club):
        return JsonResponse({"error": "Officers only."}, status=403)

    action = request.POST.get("action", "upload")

    if action == "upload":
        f = request.FILES.get("photo")
        if not f:
            return JsonResponse({"error": "Choose a photo to upload."}, status=400)
        ext = os.path.splitext(f.name)[1].lower()
        if ext not in (".jpg", ".jpeg", ".png", ".gif", ".webp"):
            return JsonResponse({"error": "Upload a JPG, PNG, GIF or WebP image."}, status=400)
        if f.size > 4 * 1024 * 1024:
            return JsonResponse({"error": "Photo must be under 4 MB."}, status=400)
        # Delete the old file so storage doesn't fill with orphans.
        if club.photo:
            club.photo.delete(save=False)
        f.name = f"{club.pk}-{uuid.uuid4().hex[:8]}{ext}"
        club.photo = f
        club.save(update_fields=["photo"])
        return JsonResponse({"ok": True, "photo_url": club.photo_url, "toast": "Club photo saved"})

    if action == "remove":
        if club.photo:
            club.photo.delete(save=False)
        club.photo = ""
        club.save(update_fields=["photo"])
        return JsonResponse({"ok": True, "photo_url": "", "toast": "Club photo removed"})

    return JsonResponse({"error": "Unknown action."}, status=400)


urlpatterns = [
    path("clubs", directory, name="clubs"),
    path("clubs/new", new, name="club_new"),
    path("clubs/<str:club_id>/chat", chat, name="club_chat"),
    path("clubs/<str:club_id>/edit", edit, name="club_edit"),
    path("clubs/<str:club_id>/delete", actions.delete),
    path("clubs/<str:club_id>/photo", photo, name="club_photo"),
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
