"""Shared club actions: follow toggle (every Follow button), alerts bell, Message (officer inquiry),
Group chat, and the dev-only approve route."""

from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string
from django.views.decorators.http import require_POST

from accounts.services import ServiceError
from core.http import done

from . import services as svc
from .models import Club

STYLES = {"post", "first", "card", "onboard", "sm"}


def _club(request: HttpRequest, club_id: str) -> Club:
    club = get_object_or_404(Club, pk=club_id)
    if not svc.can_view(request.user, club):
        raise Http404
    return club


@require_POST
def follow(request: HttpRequest, club_id: str) -> HttpResponse:
    """Toggle: not a member → follow (or request to join a private club); member/requested → leave."""
    club = _club(request, club_id)
    me = request.user
    st = svc.state(me, club)
    try:
        if st.is_member or st.requested:
            svc.leave(me, club)
            toast = f"You left {club.name}" if st.is_member else "Request withdrawn"
        else:
            result = svc.follow(me, club)
            if result == "requested":
                toast = "Request sent to the officers"
            elif request.POST.get("style") in ("post", "sm"):
                toast = f"Following {club.name}"
            elif request.POST.get("long") == "1":
                toast = f"Following {club.name}. First {club.event_noun} added to your calendar"
            else:
                toast = "Following. First meeting added to Home"
    except ServiceError as e:
        return done(request, error=str(e))
    style = request.POST.get("style", "sm")
    style = style if style in STYLES else "sm"
    uid = request.POST.get("uid", "x")[:20]
    st = svc.state(me, club)
    html = render_to_string(
        "components/follow_button.html",
        {"club": club, "member": st.is_member, "requested": st.requested, "style": style, "uid": uid},
        request=request,
    )
    return done(
        request, toast=toast, replace={f"#follow-{uid}-{club.pk}-{style}": html},
        member=st.is_member, requested=st.requested, members=st.member_count,
    )


@require_POST
def leave(request: HttpRequest, club_id: str) -> HttpResponse:
    club = _club(request, club_id)
    svc.leave(request.user, club)
    return done(request, toast=f"You left {club.name}", reload=True)


@require_POST
def alerts(request: HttpRequest, club_id: str) -> HttpResponse:
    club = _club(request, club_id)
    on = svc.toggle_alerts(request.user, club)
    return done(request, toast=f"You’ll get alerts from {club.name}" if on else "Club alerts off", on=on)


@require_POST
def message(request: HttpRequest, club_id: str) -> HttpResponse:
    """Club 'Message': opens (or creates) an inquiry thread with the officers."""
    from messaging.services import club_inquiry

    club = _club(request, club_id)
    t = club_inquiry(request.user, club)
    return done(request, redirect=f"/messages/{t.pk}")


@require_POST
def chat(request: HttpRequest, club_id: str) -> HttpResponse:
    """Members: open the club group chat (or the inquiry thread if the club has none)."""
    from messaging.services import group_chat_for

    club = _club(request, club_id)
    try:
        t = group_chat_for(request.user, club)
    except ServiceError as e:
        return done(request, error=str(e))
    return done(request, redirect=f"/messages/{t.pk}")


def dev_approve(request: HttpRequest, club_id: str) -> HttpResponse:
    """Dev-only: approve a pending club (approval process is an open decision)."""
    from django.conf import settings
    from django.contrib import messages

    if not settings.DEBUG:
        raise Http404
    club = get_object_or_404(Club, pk=club_id)
    svc.approve_club(club)
    messages.success(request, f"{club.name} approved")
    return HttpResponseRedirect(f"/clubs/{club.pk}")
