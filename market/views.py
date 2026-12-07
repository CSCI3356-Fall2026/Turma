"""Marketplace pages (GET) and the listing form behind them. Backend only: each view builds the
context for its page.

    /market                    Browse: ?q= &category= (repeatable) &min= &max= &free=1 &sort= &page=
    /market/mine               my listings, available first, then sold
    /market/saved              listings I saved, and ones I messaged a seller about
    /market/new                post a listing (GET form options, POST create → the new listing)
    /market/<id>               listing detail (sold ones too; 404 if there's a block with the seller)
    /market/<id>/edit          seller only: edit details (GET current values, POST save); 404 for others

Templates belong to the Marketplace frontend. Each view names its template (market/browse.html
and so on). Until that file exists, or with ?format=json, the same context comes back as JSON, so
the backend can be used and tested on its own. See docs/marketplace-feature.md.
"""

from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from typing import Any

from django.contrib import messages
from django.db.models import Model
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.template import TemplateDoesNotExist
from django.template.loader import get_template
from django.urls import path

from accounts.models import User
from accounts.services import ServiceError, relation
from core.constants import CAMPUS_SPOTS, DORM_LOBBIES, SAFE_SPOTS
from core.fmt import price_text
from core.http import done, is_ajax

from . import actions, moderation
from . import services as svc
from .models import CATEGORIES, Listing, ListingPhoto

SORT_LABELS = {"newest": "Newest", "price_low": "Price: low to high", "price_high": "Price: high to low"}


# ---------------------------------------------------------------- JSON until the templates exist

def _json(v: Any) -> Any:
    if isinstance(v, Listing):
        return {
            "id": v.pk, "url": f"/market/{v.pk}", "title": v.title, "description": v.description,
            "price": str(v.price), "price_label": price_text(float(v.price)), "price_suffix": v.price_suffix,
            "is_free": v.is_free, "category": v.category, "meetup_spot": v.meetup_spot, "status": v.status,
            "is_sold": v.is_sold, "cover_url": v.cover_url, "photos": _json(list(v.photos.all())),
            "seller": _json(v.seller), "sold_at": _json(v.sold_at),
            "created_at": _json(v.created_at), "updated_at": _json(v.updated_at),
        }
    if isinstance(v, ListingPhoto):
        return {"id": v.pk, "url": v.image.url, "order": v.order}
    if isinstance(v, User):
        return {"id": v.pk, "url": f"/u/{v.pk}", "name": v.name, "name_year": v.name_year, "initials": v.initials,
                "photo_url": v.photo_url}
    if isinstance(v, svc.Filters):
        return {**asdict(v), "active": v.active}
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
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


def _listing(request: HttpRequest, listing_id: str) -> Listing:
    """The listing with its seller and photos, or 404 (also when there's a block with the seller)."""
    item = get_object_or_404(svc.with_photos(Listing.objects.all()), pk=listing_id)
    if not svc.visible(request.user, item):
        raise Http404
    return item


# ---------------------------------------------------------------- pages

def browse(request: HttpRequest) -> HttpResponse:
    """listings: one page of [Listing] · has_more · next_page · filters (q, categories, price_min,
    price_max, free, sort, page, active) · categories · sorts · price_filter_max · saved_ids (the
    listing ids I saved, to mark them on the cards)."""
    f = svc.Filters.from_query(request.GET)
    rows, more = svc.browse(request.user, f)
    return _page(request, "market/browse.html", {
        "listings": rows,
        "has_more": more,
        "next_page": f.page + 1 if more else None,
        "filters": f,
        "categories": CATEGORIES,
        "sorts": SORT_LABELS,
        "price_filter_max": svc.PRICE_FILTER_MAX,
        "saved_ids": sorted(svc.saved_ids(request.user)),
    })


def mine(request: HttpRequest) -> HttpResponse:
    """listings: [Listing] available first, then sold · active_count · sold_count."""
    rows = svc.mine(request.user)
    sold = sum(1 for r in rows if r.is_sold)
    return _page(request, "market/mine.html", {
        "listings": rows, "active_count": len(rows) - sold, "sold_count": sold,
    })


def saved(request: HttpRequest) -> HttpResponse:
    """listings: [Listing] I saved, most recently saved first (sold ones stay) · pursued: [Listing]
    I contacted a seller about."""
    return _page(request, "market/saved.html", {
        "listings": svc.saved_by(request.user), "pursued": svc.pursued_by(request.user),
    })


def detail(request: HttpRequest, listing_id: str) -> HttpResponse:
    """listing · is_seller · relation (me → seller: self | connected | sent | received | none) ·
    sold_to (the buyer, seller only; null for "Someone not on Turma") · is_saved (always false
    for the seller, who can't save their own listing) · is_pursued (I've contacted the seller about
    it)."""
    item = _listing(request, listing_id)
    seller = svc.is_seller(request.user, item)
    return _page(request, "market/detail.html", {
        "listing": item,
        "is_seller": seller,
        "relation": relation(request.user, item.seller),
        "sold_to": item.sold_to if seller else None,
        "buyers": svc.inquirers(item) if seller else [],
        "is_saved": False if seller else svc.is_saved(request.user, item),
        "is_pursued": False if seller else svc.is_pursued(request.user, item),
    })


# ---------------------------------------------------------------- post and edit (one form)

def _form_page(request: HttpRequest, item: Listing | None, values: dict, error: str = "",
               field: str = "") -> HttpResponse:
    """listing (None when posting) · v: field values · error · error_field · categories ·
    meetup_spots (every safe spot; the first is the default) · campus_spots + dorm_lobbies (the
    same spots, split for the form) · limits."""
    if error and is_ajax(request):
        return done(request, error=error, field=field)
    return _page(request, "market/form.html", {
        "listing": item,
        "v": values,
        "error": error,
        "error_field": field,
        "categories": CATEGORIES,
        "meetup_spots": SAFE_SPOTS,
        "campus_spots": CAMPUS_SPOTS,
        "dorm_lobbies": DORM_LOBBIES,
        "not_allowed": moderation.not_allowed(),  # the "What can't I sell?" note
        "limits": {"title": svc.TITLE_MAX, "description": svc.DESCRIPTION_MAX, "price_suffix": svc.SUFFIX_MAX,
                   "price": str(svc.PRICE_MAX), "photos": svc.PHOTOS_MAX, "photo_mb": svc.PHOTO_MAX_BYTES // 2**20, "photo_bytes": svc.PHOTO_MAX_BYTES},
    }, status=400 if error else 200)


def _posted_values(request: HttpRequest) -> dict:
    """The listing fields from the form. The meetup spot is the picked campus spot, or else the dorm
    lobby typed in the form's dorm box (meetup_spot_dorm). The service still checks it's a safe spot."""
    values = {k: request.POST.get(k, "") for k in svc.FIELDS}
    if not values["meetup_spot"]:
        values["meetup_spot"] = " ".join(request.POST.get("meetup_spot_dorm", "").split())
    return values


def _saved(request: HttpRequest, item: Listing, toast: str) -> HttpResponse:
    if is_ajax(request):
        return done(request, toast=toast, redirect=f"/market/{item.pk}", listing=item.pk)
    messages.success(request, toast)
    return HttpResponseRedirect(f"/market/{item.pk}")


def new(request: HttpRequest) -> HttpResponse:
    if request.method != "POST":
        return _form_page(request, None, {"meetup_spot": SAFE_SPOTS[0], "price_suffix": ""})
    values = _posted_values(request)
    try:
        item = svc.create_listing(request.user, values, request.FILES.getlist("photos"))
    except ServiceError as e:
        return _form_page(request, None, values, str(e), getattr(e, "field", ""))
    if is_ajax(request):
        # market.js posts the cover this way, uploads the other photos one by one, then opens the
        # listing; the toast waits for that page.
        messages.success(request, "Listing posted")
        return done(request, redirect=f"/market/{item.pk}", listing=item.pk)
    return _saved(request, item, "Listing posted")


def edit(request: HttpRequest, listing_id: str) -> HttpResponse:
    item = _listing(request, listing_id)
    if not svc.is_seller(request.user, item):
        raise Http404
    if request.method != "POST":
        failed = request.GET.get("photos_failed", "")
        if failed.isdigit() and int(failed):
            n = int(failed)
            messages.error(request, f"{n} photo{'s' if n > 1 else ''} couldn’t upload. Add {'them' if n > 1 else 'it'} below.")
        return _form_page(request, item, {k: getattr(item, k) for k in svc.FIELDS})
    values = _posted_values(request)
    try:
        svc.update_listing(request.user, item, values)
    except ServiceError as e:
        return _form_page(request, item, values, str(e), getattr(e, "field", ""))
    return _saved(request, item, "Listing saved")


urlpatterns = [
    path("market", browse, name="market"),
    path("market/mine", mine, name="market_mine"),
    path("market/saved", saved, name="market_saved"),
    path("market/new", new, name="market_new"),
    path("market/<str:listing_id>/edit", edit, name="listing_edit"),
    path("market/<str:listing_id>/delete", actions.delete),
    path("market/<str:listing_id>/sold", actions.sold),
    path("market/<str:listing_id>/relist", actions.relist),
    path("market/<str:listing_id>/save", actions.save),
    path("market/<str:listing_id>/unsave", actions.unsave),
    path("market/<str:listing_id>/message", actions.message),
    path("market/<str:listing_id>/photos", actions.add_photo),
    path("market/<str:listing_id>/photos/<int:photo_id>/delete", actions.remove_photo),
    path("market/<str:listing_id>", detail, name="listing"),  # last, so /market/new and /mine aren't ids
]
