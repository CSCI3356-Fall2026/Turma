"""Club actions (POST). Each one asks clubs.services, which owns every rule, then ends with done().

    /clubs/<id>/join      join an open club, or ask to join one that needs approval
    /clubs/<id>/cancel    take back a request to join
    /clubs/<id>/leave     leave (members and officers; the president hands over first)
    /clubs/<id>/delete    president: delete the club and everything in it
    /clubs/<id>/requests/<rid>/approve|decline      officers: answer a request to join
    /clubs/<id>/members/<uid>/remove                officers: remove a member (president: officers too)
    /clubs/<id>/members/<uid>/role                  president: make officer (with a title) or member
    /clubs/<id>/members/<uid>/president             president: hand the club over
    /clubs/<id>/announcements                       officers: post an announcement (members are notified)
    /clubs/<id>/announcements/<aid>/delete          officers: take one down
"""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from accounts.models import User
from accounts.services import ServiceError
from core.http import done

from . import services as svc
from .models import Club


def _club(club_id: str) -> Club:
    return get_object_or_404(Club, pk=club_id)


@require_POST
def join(request: HttpRequest, club_id: str) -> HttpResponse:
    club = _club(club_id)
    try:
        result = svc.join(request.user, club)
    except ServiceError as e:
        return done(request, error=str(e))
    if result == "requested":
        return done(request, toast="Request sent. An officer will review it.", state=result)
    return done(request, toast=f"You joined {club.name}", state=result)


@require_POST
def cancel(request: HttpRequest, club_id: str) -> HttpResponse:
    club = _club(club_id)
    try:
        svc.cancel_request(request.user, club)
    except ServiceError as e:
        return done(request, error=str(e))
    return done(request, toast="Request cancelled")


@require_POST
def leave(request: HttpRequest, club_id: str) -> HttpResponse:
    club = _club(club_id)
    try:
        svc.leave(request.user, club)
    except ServiceError as e:
        return done(request, error=str(e))
    return done(request, toast=f"You left {club.name}", redirect=f"/clubs/{club.pk}")


@require_POST
def delete(request: HttpRequest, club_id: str) -> HttpResponse:
    club = _club(club_id)
    try:
        svc.delete_club(request.user, club)
    except ServiceError as e:
        return done(request, error=str(e))
    return done(request, toast=f"{club.name} was deleted", redirect="/clubs")


def _answer(request: HttpRequest, club_id: str, request_id: int, approve: bool) -> HttpResponse:
    club = _club(club_id)
    try:
        if approve:
            who = svc.approve_request(request.user, club, request_id)
        else:
            who = svc.decline_request(request.user, club, request_id)
    except ServiceError as e:
        return done(request, error=str(e))
    return done(request, toast=f"{who.name} joined {club.name}" if approve else "Request declined")


@require_POST
def approve(request: HttpRequest, club_id: str, request_id: int) -> HttpResponse:
    return _answer(request, club_id, request_id, approve=True)


@require_POST
def decline(request: HttpRequest, club_id: str, request_id: int) -> HttpResponse:
    return _answer(request, club_id, request_id, approve=False)


@require_POST
def remove(request: HttpRequest, club_id: str, user_id: str) -> HttpResponse:
    club, who = _club(club_id), get_object_or_404(User, pk=user_id)
    try:
        svc.remove_member(request.user, club, who)
    except ServiceError as e:
        return done(request, error=str(e))
    return done(request, toast=f"{who.name} was removed")


@require_POST
def role(request: HttpRequest, club_id: str, user_id: str) -> HttpResponse:
    club, who = _club(club_id), get_object_or_404(User, pk=user_id)
    try:
        m = svc.set_role(request.user, club, who, request.POST.get("role", ""), request.POST.get("title", ""))
    except ServiceError as e:
        return done(request, error=str(e))
    if m.role == "officer":
        return done(request, toast=f"{who.name} is {('the ' + m.title) if m.title else 'an officer'}")
    return done(request, toast=f"{who.name} is a member")


@require_POST
def president(request: HttpRequest, club_id: str, user_id: str) -> HttpResponse:
    club, who = _club(club_id), get_object_or_404(User, pk=user_id)
    try:
        svc.transfer_presidency(request.user, club, who)
    except ServiceError as e:
        return done(request, error=str(e))
    return done(request, toast=f"{who.name} is now president", redirect=f"/clubs/{club.pk}")


@require_POST
def announce(request: HttpRequest, club_id: str) -> HttpResponse:
    club = _club(club_id)
    try:
        svc.announce(request.user, club, request.POST.get("text", ""))
    except ServiceError as e:
        return done(request, error=str(e))
    return done(request, toast="Announcement posted")


@require_POST
def unannounce(request: HttpRequest, club_id: str, announcement_id: int) -> HttpResponse:
    club = _club(club_id)
    try:
        svc.delete_announcement(request.user, club, announcement_id)
    except ServiceError as e:
        return done(request, error=str(e))
    return done(request, toast="Announcement deleted")
