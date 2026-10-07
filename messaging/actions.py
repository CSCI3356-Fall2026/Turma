"""Shared messaging actions: open a DM with a connection (profile 'Message', connection rows)."""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from accounts.models import User
from accounts.services import ServiceError
from core.http import done

from . import services as svc


@require_POST
def dm(request: HttpRequest, user_id: str) -> HttpResponse:
    other = get_object_or_404(User, pk=user_id)
    try:
        t = svc.dm_with(request.user, other)
    except ServiceError as e:
        return done(request, error=str(e))
    return done(request, redirect=f"/messages/{t.pk}")
