"""Club actions (POST). Each one asks clubs.services, which owns every rule, then ends with done().

    /clubs/<id>/join      join an open club, or ask to join one that needs approval
    /clubs/<id>/cancel    take back a request to join
    /clubs/<id>/leave     leave (members and officers; the president hands over first)
    /clubs/<id>/delete    president: delete the club and everything in it
"""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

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
