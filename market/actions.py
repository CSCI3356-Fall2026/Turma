"""Shared market actions: save heart (every tile), Connect to message, Message seller."""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from accounts.services import ServiceError
from core.http import done

from . import services as svc
from .models import Listing


@require_POST
def save(request: HttpRequest, listing_id: str) -> HttpResponse:
    item = get_object_or_404(Listing, pk=listing_id)
    on = svc.toggle_save(request.user, item)
    toast = request.POST.get("_ok_off") if not on else request.POST.get("_ok_on")
    return done(request, toast=toast or None, saved=on, count=request.user.saved_listings.count())


@require_POST
def connect(request: HttpRequest, listing_id: str) -> HttpResponse:
    """'Connect to message': a connection request whose note is about the listing."""
    item = get_object_or_404(Listing, pk=listing_id)
    try:
        svc.connect_to_message(request.user, item)
    except ServiceError as e:
        return done(request, error=str(e))
    return done(request, toast=f"Request sent. You can message {item.seller.first} once they accept", reload=True)


@require_POST
def message(request: HttpRequest, listing_id: str) -> HttpResponse:
    """'Message seller': opens or creates the market thread; a new one gets a prefilled question."""
    from messaging.services import market_thread

    item = get_object_or_404(Listing, pk=listing_id)
    try:
        t, created = market_thread(request.user, item)
    except ServiceError as e:
        return done(request, error=str(e))
    url = f"/messages/{t.pk}"
    if created or not t.messages.exists():
        url += "?prefill=1"
    return done(request, redirect=url)
