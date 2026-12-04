"""Marketplace actions (POST). Each one asks market.services, which owns every rule, then ends
with done(): JSON for fetch() requests, a redirect plus a toast for plain forms.

    /market/<id>/delete                       seller: delete the listing and its photos
    /market/<id>/sold                         seller: mark sold; optional `buyer` = a student id
                                              (leave it empty for "Someone not on Turma")
    /market/<id>/relist                       seller: put a sold listing back up
    /market/<id>/photos                       seller: add one photo (file field `photo`)
    /market/<id>/photos/<photo_id>/delete     seller: remove a photo (not the last one)
    /market/<id>/save                         anyone but the seller: save the listing (not a sold one)
    /market/<id>/unsave                       remove it from your saved listings
    /market/<id>/message                      anyone but the seller: message them about it (`text`); if
                                              not connected, sends a connection request instead

Errors come back as {"ok": false, "error": "...", "field": "..."} with status 400; `field` names
the form field a validation error belongs to, when there is one.
"""

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from accounts.models import User
from accounts.services import ServiceError
from core.http import done

from . import services as svc
from .models import Listing


def _listing(request: HttpRequest, listing_id: str) -> Listing:
    item = get_object_or_404(Listing, pk=listing_id)
    if not svc.visible(request.user, item):
        raise Http404
    return item


def _failed(request: HttpRequest, e: ServiceError) -> HttpResponse:
    return done(request, error=str(e), field=getattr(e, "field", ""))


@require_POST
def delete(request: HttpRequest, listing_id: str) -> HttpResponse:
    item = _listing(request, listing_id)
    try:
        svc.delete_listing(request.user, item)
    except ServiceError as e:
        return _failed(request, e)
    return done(request, toast="Listing deleted", redirect="/market/mine")


@require_POST
def sold(request: HttpRequest, listing_id: str) -> HttpResponse:
    item = _listing(request, listing_id)
    buyer_id = request.POST.get("buyer", "").strip()
    buyer = User.objects.filter(pk=buyer_id).first() if buyer_id else None
    if buyer_id and buyer is None:
        return done(request, error="That student isn’t on Turma. Pick “Someone not on Turma” instead.")
    try:
        svc.mark_sold(request.user, item, buyer)
    except ServiceError as e:
        return _failed(request, e)
    return done(request, toast="Marked as sold", status_value="sold")


@require_POST
def relist(request: HttpRequest, listing_id: str) -> HttpResponse:
    item = _listing(request, listing_id)
    try:
        svc.relist(request.user, item)
    except ServiceError as e:
        return _failed(request, e)
    return done(request, toast="Listing is back on the market", status_value="available")


@require_POST
def add_photo(request: HttpRequest, listing_id: str) -> HttpResponse:
    item = _listing(request, listing_id)
    f = request.FILES.get("photo")
    if f is None:
        return done(request, error="Choose a photo to add.", field="photos")
    try:
        p = svc.add_photo(request.user, item, f)
    except ServiceError as e:
        return _failed(request, e)
    return done(request, toast="Photo added", photo={"id": p.pk, "url": p.image.url, "order": p.order})


@require_POST
def remove_photo(request: HttpRequest, listing_id: str, photo_id: int) -> HttpResponse:
    item = _listing(request, listing_id)
    try:
        svc.remove_photo(request.user, item, photo_id)
    except ServiceError as e:
        return _failed(request, e)
    return done(request, toast="Photo removed")


@require_POST
def save(request: HttpRequest, listing_id: str) -> HttpResponse:
    item = _listing(request, listing_id)
    try:
        svc.save_listing(request.user, item)
    except ServiceError as e:
        return _failed(request, e)
    return done(request, toast="Saved to your profile", saved=True)


@require_POST
def unsave(request: HttpRequest, listing_id: str) -> HttpResponse:
    item = _listing(request, listing_id)
    svc.unsave_listing(request.user, item)
    return done(request, toast="Removed from saved", saved=False)


@require_POST
def message(request: HttpRequest, listing_id: str) -> HttpResponse:
    """Message seller (connected) or Connect to message (not yet): field `text`."""
    item = _listing(request, listing_id)
    try:
        t, outcome = svc.contact_seller(request.user, item, request.POST.get("text", ""))
    except ServiceError as e:
        return _failed(request, e)
    if outcome == "sent":
        return done(request, toast="Message sent", redirect=f"/messages/{t.pk}", outcome=outcome)
    return done(
        request, toast="Request sent. You can message once they accept.",
        redirect=f"/market/{item.pk}", outcome=outcome, relation="sent",
    )
