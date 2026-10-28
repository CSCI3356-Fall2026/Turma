"""Shared messaging actions: open a DM with a connection (profile 'Message', connection rows)."""

from django.http import HttpRequest, HttpResponse
from django.views.decorators.http import require_POST

from accounts.services import ServiceError, student_users
from core.http import done

from . import services as svc


@require_POST
def dm(request: HttpRequest, user_id: str) -> HttpResponse:
    other = student_users().filter(pk=user_id).first()
    if other is None:
        return done(request, error=svc.CONNECTION_REQUIRED)
    try:
        t = svc.dm_with(request.user, other)
    except ServiceError as e:
        return done(request, error=str(e))
    return done(request, redirect=f"/messages/{t.pk}")
