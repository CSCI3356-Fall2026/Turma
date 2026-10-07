"""Market pages (spec §11.7): Browse, Saved, Your listings, Listing detail, Create/Edit listing,
plus the mark-as-sold, rating and Move-out endpoints used by components/mark_sold.html."""

from urllib.parse import quote, urlencode

from django.contrib import messages
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.template.loader import render_to_string
from django.urls import path
from django.views.decorators.http import require_GET, require_POST

from accounts.models import User
from accounts.services import ServiceError
from core.constants import LISTING_CATEGORIES, SAFE_SPOTS
from core.fmt import plural
from core.http import done, is_ajax

from . import services as svc
from .models import Listing

# Filter options: mocked ones first, extras appended (spec §14).
FILTER_AREAS = ["Upper", "Newton", "Off-campus", "Lower", "Middle"]
FILTER_CATEGORIES = ["Textbooks", "Furniture", "Bikes", "Tickets", "Electronics", "Other"]
MOVE_OUT_ON = "Move-out mode on. We’ll alert you to free curb finds."


# ---------------------------------------------------------------- helpers

def _filters(request: HttpRequest) -> svc.MarketFilters:
    f = svc.MarketFilters.from_query(request.GET, move_out=request.user.move_out_mode)
    if f.price_min > f.price_max:
        f.price_min, f.price_max = f.price_max, f.price_min
    return f


def _filter_query(f: svc.MarketFilters) -> list[tuple[str, str]]:
    """Canonical GET params for a filter set (used for paging and chip links)."""
    q: list[tuple[str, str]] = [("area", a) for a in f.areas] + [("cat", c) for c in f.categories]
    if f.price_min > 0:
        q.append(("min", str(f.price_min)))
    if f.price_max < svc.PRICE_MAX:
        q.append(("max", str(f.price_max)))
    if f.free:
        q.append(("free", "1"))
    return q


def _url(q: list[tuple[str, str]], base: str = "/market") -> str:
    s = urlencode(q)
    return f"{base}?{s}" if s else base


def _chip_links(f: svc.MarketFilters) -> dict[str, str]:
    """Quick chips toggle one filter and keep the rest (synced with the sheet / rail)."""
    base = _filter_query(f)

    def without(key: str, value: str | None = None) -> list[tuple[str, str]]:
        return [(k, v) for k, v in base if not (k == key and (value is None or v == value))]

    under = without("max") if f.under_50 else [*without("max"), ("max", "50")]
    free = without("free") if f.free else [*base, ("free", "1")]
    text = without("cat", "Textbooks") if "Textbooks" in f.categories else [*base, ("cat", "Textbooks")]
    return {"under50": _url(under), "free": _url(free), "textbooks": _url(text)}


def _page(request: HttpRequest, f: svc.MarketFilters, items: list[Listing], page: int, variant: str):
    start = (page - 1) * svc.PER_PAGE
    rows = items[start:start + svc.PER_PAGE]
    nxt = ""
    if len(items) > start + svc.PER_PAGE:
        q = _filter_query(f) + [("page", str(page + 1))]
        if variant:
            q.append(("v", variant))
        nxt = _url(q, "/market/page")
    return rows, nxt


def _seller_line(u: User) -> str:
    """'12 sales · 4.9' (rating omitted until there is one)."""
    s = plural(u.sales, "sale")
    return f"{s} · {u.rating_text}" if u.rating is not None else s


def _cta(me: User, item: Listing) -> str:
    state = svc.cta_state(me, item)
    if state == "own" and item.is_sold:
        return "sold"
    return state


def _maps_url(spot: str) -> str:
    return "https://www.google.com/maps/search/?api=1&query=" + quote(f"{spot}, Boston College")


def _rail_ctx(me: User) -> dict:
    return {"saved_count": len(svc.saved(me))}


def _done_reload(request: HttpRequest, toast: str, **data) -> HttpResponse:
    """Success that reloads the page: the toast rides along as a server message so it shows after the reload."""
    if is_ajax(request):
        messages.success(request, toast)
        return done(request, reload=True, **data)
    return done(request, toast=toast, **data)


def _own_listing(request: HttpRequest, listing_id: str) -> Listing:
    item = get_object_or_404(Listing.objects.select_related("seller"), pk=listing_id)
    if item.seller_id != request.user.pk:
        raise Http404
    return item


# ---------------------------------------------------------------- Browse

@require_GET
def browse(request: HttpRequest) -> HttpResponse:
    me = request.user
    if request.GET.get("moveout") == "1" and not me.move_out_mode:
        svc.set_move_out(me, True)
        messages.success(request, MOVE_OUT_ON)
    f = _filters(request)
    ctx: dict = {
        "f": f, "areas": FILTER_AREAS, "categories": FILTER_CATEGORIES, "price_max": svc.PRICE_MAX,
        "chips": _chip_links(f), **_rail_ctx(me),
        "near": f.areas[0] if len(f.areas) == 1 else "",
    }
    if request.fail_mode:
        ctx["failed"] = True
        return render(request, "market/browse.html", ctx)
    items = svc.browse(me, f)
    m_rows, m_next = _page(request, f, items, 1, "")
    d_rows, d_next = _page(request, f, items, 1, "spot")
    preview = svc.preview_listing(me, request.session, items)
    ctx.update(
        total=len(items), m_rows=m_rows, m_next=m_next, d_rows=d_rows, d_next=d_next,
        saved_ids=svc.saved_ids(me), preview=preview,
        preview_cta=_cta(me, preview) if preview else "",
        preview_seller=_seller_line(preview.seller) if preview else "",
    )
    return render(request, "market/browse.html", ctx)


@require_GET
def browse_page(request: HttpRequest) -> HttpResponse:
    """Infinite scroll: JSON {html, next} with the next 12 tiles."""
    if request.fail_mode:
        return JsonResponse({"ok": False, "error": "Couldn’t load listings."}, status=503)
    try:
        page = max(1, int(request.GET.get("page", "1")))
    except ValueError:
        page = 1
    variant = "spot" if request.GET.get("v") == "spot" else ""
    f = _filters(request)
    rows, nxt = _page(request, f, svc.browse(request.user, f), page, variant)
    html = render_to_string(
        "market/_tiles.html", {"rows": rows, "saved_ids": svc.saved_ids(request.user), "variant": variant}, request=request,
    )
    return JsonResponse({"ok": True, "html": html, "next": nxt})


@require_POST
def move_out(request: HttpRequest) -> HttpResponse:
    """Move-out mode switch (banner, filters sheet and desktop rail share this state)."""
    me = request.user
    raw = request.POST.get("on")
    on = (raw == "1") if raw in ("0", "1") else not me.move_out_mode
    svc.set_move_out(me, on)
    return _done_reload(request, MOVE_OUT_ON if on else "Move-out mode off", on=on)


# ---------------------------------------------------------------- Saved / Your listings

@require_GET
def saved_page(request: HttpRequest) -> HttpResponse:
    me = request.user
    ctx: dict = {**_rail_ctx(me)}
    if request.fail_mode:
        ctx["failed"] = True
    else:
        rows = svc.saved(me)
        ctx.update(rows=rows, n=len(rows), saved_ids={x.pk for x in rows})
    return render(request, "market/saved.html", ctx)


@require_GET
def mine_page(request: HttpRequest) -> HttpResponse:
    me = request.user
    ctx: dict = {**_rail_ctx(me)}
    if request.fail_mode:
        ctx["failed"] = True
    else:
        rows = svc.mine(me)
        ctx.update(
            rows=[{"item": x, "inquiries": svc.inquiries_text(x)} for x in rows],
            active=sum(1 for x in rows if not x.is_sold), sold=sum(1 for x in rows if x.is_sold),
        )
    return render(request, "market/mine.html", ctx)


# ---------------------------------------------------------------- Detail

@require_GET
def detail(request: HttpRequest, listing_id: str) -> HttpResponse:
    me = request.user
    item = get_object_or_404(Listing.objects.select_related("seller"), pk=listing_id)
    if not svc.visible_listing(me, item):
        raise Http404
    svc.remember_viewed(request.session, item)
    photos = list(item.photos.all())
    ctx = {
        "item": item, "photos": photos, "total": len(photos) or item.photo_count,
        "cta": _cta(me, item), "saved": svc.is_saved(me, item), "own": item.seller_id == me.pk,
        "seller_line": _seller_line(item.seller), "maps_url": _maps_url(item.meetup_spot),
        **_rail_ctx(me),
    }
    return render(request, "market/detail.html", ctx)


# ---------------------------------------------------------------- Create / Edit

def _form_values(item: Listing | None) -> dict[str, str]:
    if item is None:
        return {"title": "", "price": "", "category": "Furniture", "description": "", "meetup_spot": SAFE_SPOTS[0]}
    price = item.price
    return {
        "title": item.title, "price": str(int(price)) if price == int(price) else str(price),
        "category": item.category, "description": item.description, "meetup_spot": item.meetup_spot,
    }


def _listing_form(request: HttpRequest, item: Listing | None) -> HttpResponse:
    me = request.user
    values = _form_values(item)
    errors: dict[str, str] = {}
    if request.method == "POST":
        values = {k: request.POST.get(k, "") for k in values}
        photos = request.FILES.getlist("photos")
        data = svc.ListingInput(**values)
        errors = svc.validate_listing(data, len(photos), editing=item is not None)
        if len(photos) > 6:
            errors["photos"] = "Add up to 6 photos."
        elif any(p.size > 5 * 1024 * 1024 for p in photos):
            errors["photos"] = "Photos can be up to 5 MB each."
        elif any(not (getattr(p, "content_type", "") or "").startswith("image/") for p in photos):
            errors["photos"] = "Photos must be images."
        if not errors:
            try:
                saved = svc.save_listing(me, data, photos, item)
            except ServiceError as e:
                errors["form"] = str(e)
            else:
                if item is None:
                    svc.alert_free_listing(saved)
                return done(
                    request, toast="Listing posted" if item is None else "Listing updated",
                    redirect=f"/market/{saved.pk}",
                )
    ctx = {
        "item": item, "values": values, "errors": errors, "categories": LISTING_CATEGORIES,
        "spots": SAFE_SPOTS, "editing": item is not None,
        "existing_photos": list(item.photos.all()) if item is not None else [],
        **_rail_ctx(me),
    }
    # Errors re-render with 200 so the browser logs no failed-resource console error.
    return render(request, "market/form.html", ctx)


def create(request: HttpRequest) -> HttpResponse:
    if request.method not in ("GET", "POST"):
        return HttpResponse(status=405)
    return _listing_form(request, None)


def edit(request: HttpRequest, listing_id: str) -> HttpResponse:
    if request.method not in ("GET", "POST"):
        return HttpResponse(status=405)
    return _listing_form(request, _own_listing(request, listing_id))


# ---------------------------------------------------------------- Mark as sold & ratings

@require_POST
def sold(request: HttpRequest, listing_id: str) -> HttpResponse:
    """'Who bought it?' → listing sold; a Turma buyer opens the rating overlay (components/mark_sold.html)."""
    item = get_object_or_404(Listing.objects.select_related("seller"), pk=listing_id)
    p = "d" if request.POST.get("p") == "d" else "m"
    buyer_id = request.POST.get("buyer", "")
    buyer = None
    if buyer_id:
        buyer = next((u for u in svc.interested_buyers(item) if u.pk == buyer_id), None)
        if buyer is None:
            return done(request, error="Pick who bought it.")
    try:
        svc.mark_sold(request.user, item, buyer)
    except ServiceError as e:
        return done(request, error=str(e))
    if buyer is None or not is_ajax(request):
        return _done_reload(request, "Marked as sold")
    html = render_to_string("market/_rate_overlay.html", {"item": item, "p": p, "to": buyer}, request=request)
    oid = f"{p}-rate-{item.pk}"
    return done(request, toast="Marked as sold", replace={f"#{oid}": html}, open=oid, buyer=buyer.pk, buyer_name=buyer.name)


@require_POST
def rate(request: HttpRequest, listing_id: str) -> HttpResponse:
    """Seller rates the buyer (after Mark as sold) or the buyer rates the seller (from the thread)."""
    item = get_object_or_404(Listing, pk=listing_id)
    to_user = User.objects.filter(pk=request.POST.get("to", "")).first()
    if to_user is None:
        return done(request, error="Couldn’t find that person.")
    try:
        stars = int(request.POST.get("stars", "0"))
    except ValueError:
        stars = 0
    try:
        svc.rate(request.user, item, to_user, stars)
    except ServiceError as e:
        return done(request, error=str(e))
    return _done_reload(request, "Thanks for rating")


urlpatterns = [
    path("market", browse, name="market"),
    path("market/page", browse_page, name="market_page"),
    path("market/saved", saved_page, name="market_saved"),
    path("market/mine", mine_page, name="market_mine"),
    path("market/new", create, name="market_new"),
    path("market/moveout", move_out, name="market_moveout"),
    path("market/<str:listing_id>", detail, name="listing"),
    path("market/<str:listing_id>/edit", edit, name="listing_edit"),
    path("market/<str:listing_id>/sold", sold, name="listing_sold"),
    path("market/<str:listing_id>/rate", rate, name="listing_rate"),
]
