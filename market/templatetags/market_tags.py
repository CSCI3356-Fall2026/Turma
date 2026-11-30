"""Marketplace template helpers: category art, Browse links that add or drop one filter, and the
price tile on cards. Load with {% load market_tags %}."""

from django import template
from django.http import QueryDict

register = template.Library()

# Icon shown when a listing has no photo yet (core.icons names).
CATEGORY_ICONS = {
    "Textbooks": "book", "Furniture": "fridge", "Bikes": "bike", "Tickets": "ticket",
    "Electronics": "music", "Other": "bag",
}
# Placeholder gradient per category (the .g1–.g6 classes in turma.css).
CATEGORY_ART = {
    "Textbooks": "g1", "Furniture": "g2", "Bikes": "g3", "Tickets": "g5", "Electronics": "g4", "Other": "g6",
}


@register.filter
def cat_icon(category: str) -> str:
    return CATEGORY_ICONS.get(category, "bag")


@register.filter
def cat_art(category: str) -> str:
    return CATEGORY_ART.get(category, "g6")


def _url(q: QueryDict) -> str:
    q = q.copy()
    q.pop("page", None)  # a new filter starts again at page 1
    s = q.urlencode()
    return f"/market?{s}" if s else "/market"


@register.simple_tag
def toggle_category(request, category: str) -> str:
    """Browse URL with `category` added, or removed if it's already on."""
    q = request.GET.copy()
    cats = [c for c in q.getlist("category") if c != category]
    if category not in request.GET.getlist("category"):
        cats.append(category)
    q.setlist("category", cats)
    return _url(q)


@register.simple_tag
def only_category(request, category: str = "") -> str:
    """Browse URL showing just this category (or every category when empty), keeping the rest."""
    q = request.GET.copy()
    q.setlist("category", [category] if category else [])
    return _url(q)


@register.simple_tag
def without(request, *keys: str) -> str:
    """Browse URL with these query keys dropped (the ✕ on an active-filter chip)."""
    q = request.GET.copy()
    for k in keys:
        q.pop(k, None)
    return _url(q)


@register.simple_tag
def page_url(request, page) -> str:
    q = request.GET.copy()
    q["page"] = page
    return f"/market?{q.urlencode()}"


@register.filter
def price_parts(listing) -> dict:
    """The price tile on a card: {"top": "PRICE", "big": "$40"}, or Free."""
    from core.fmt import price_text

    if listing.is_free:
        return {"top": "PRICE", "big": "Free"}
    return {"top": listing.price_suffix.upper()[:12] if listing.price_suffix else "PRICE",
            "big": price_text(float(listing.price))}
