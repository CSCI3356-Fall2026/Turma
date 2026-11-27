"""Marketplace rules. Views and actions call these and never check ownership themselves.

Who can do what:
    any student   browse and search, open a listing, post a listing
    the seller    + edit, delete, add or remove photos, mark sold, relist

Every listing needs a title, a description, a price (0 = Free), a category, a campus safe
meetup spot and 1 to 6 photos (images, 5 MB or less each). Sold listings leave Browse but stay
viewable, because profiles link to them. Listings from people with a block either way are hidden.
"""

import os
import uuid
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Prefetch, QuerySet

from accounts.models import User
from accounts.services import ServiceError, blocked_ids
from core.clock import now
from core.constants import SAFE_SPOTS

from .models import AVAILABLE, CATEGORIES, SOLD, Listing, ListingPhoto

TITLE_MAX, DESCRIPTION_MAX, SUFFIX_MAX = 60, 1000, 20
PRICE_MAX = Decimal("10000")  # catches typos like $50000; Browse's slider only goes to $500
PHOTOS_MIN, PHOTOS_MAX = 1, 6
PHOTO_MAX_BYTES = 5 * 1024 * 1024
PHOTO_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".webp")  # no .svg: it can carry scripts
FIELDS = ("title", "description", "price", "price_suffix", "category", "meetup_spot")


class ListingError(ServiceError):
    """A form problem, with the field it belongs to so the frontend can show it in place."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


# ---------------------------------------------------------------- reading

def with_photos(qs: QuerySet[Listing]) -> QuerySet[Listing]:
    """Seller in the same query and every listing's photos in one more, so a page of listings
    costs two queries no matter how many there are (no N+1)."""
    return qs.select_related("seller", "sold_to").prefetch_related(
        Prefetch("photos", queryset=ListingPhoto.objects.order_by("order", "pk"))
    )


def is_seller(me: User, listing: Listing) -> bool:
    return listing.seller_id == me.pk


def visible(me: User, listing: Listing) -> bool:
    """Anyone can open a listing, sold or not, unless there's a block between them and the seller."""
    return is_seller(me, listing) or listing.seller_id not in blocked_ids(me)


def mine(me: User) -> list[Listing]:
    """My listings: available first, then sold, newest first within each."""
    return list(with_photos(me.listings.order_by("status", "-created_at", "-pk")))


def listings_by(user: User, include_sold: bool = True, viewer: User | None = None) -> list[Listing]:
    """A student's listings for their profile, newest first. Sold ones keep status "sold".
    With a viewer who has a block with this student, the list is empty."""
    if viewer is not None and viewer.pk != user.pk and user.pk in blocked_ids(viewer):
        return []
    qs = user.listings.all()
    if not include_sold:
        qs = qs.filter(status=AVAILABLE)
    return list(with_photos(qs.order_by("-created_at", "-pk")))


# ---------------------------------------------------------------- guards

def _require_seller(me: User, listing: Listing) -> None:
    if not is_seller(me, listing):
        raise ServiceError("Only the seller can do that.")


# ---------------------------------------------------------------- validation

def parse_price(raw) -> Decimal:
    """'$35' / '35' / '4.50' → Decimal. 0 means Free."""
    text = str(raw if raw is not None else "").strip().lstrip("$").replace(",", "")
    if not text:
        raise ListingError("price", "Enter a price. Use 0 for Free.")
    try:
        price = Decimal(text)
    except InvalidOperation:
        raise ListingError("price", "Enter a price in dollars, like 35 or 4.50.")
    if not price.is_finite():
        raise ListingError("price", "Enter a price in dollars, like 35 or 4.50.")
    if price < 0:
        raise ListingError("price", "Prices can’t be negative. Use 0 for Free.")
    if price > PRICE_MAX:
        raise ListingError("price", f"Prices can be up to ${PRICE_MAX:,.0f}.")
    if price != price.quantize(Decimal("0.01")):
        raise ListingError("price", "Use dollars and cents, like 4.50.")
    return price.quantize(Decimal("0.01"))


def clean_fields(fields: dict) -> dict:
    """Trimmed, checked listing fields. Raises ListingError with the first problem."""
    title = " ".join(str(fields.get("title", "")).split())
    description = str(fields.get("description", "")).strip()
    suffix = " ".join(str(fields.get("price_suffix", "")).split())
    category = str(fields.get("category", ""))
    spot = str(fields.get("meetup_spot", ""))
    if not title:
        raise ListingError("title", "Add a title.")
    if len(title) > TITLE_MAX:
        raise ListingError("title", f"Keep the title under {TITLE_MAX} characters.")
    price = parse_price(fields.get("price"))
    if len(suffix) > SUFFIX_MAX:
        raise ListingError("price_suffix", f"Keep that note under {SUFFIX_MAX} characters, like “for 2”.")
    if category not in CATEGORIES:
        raise ListingError("category", "Pick a category.")
    if not description:
        raise ListingError("description", "Add a description.")
    if len(description) > DESCRIPTION_MAX:
        raise ListingError("description", f"Keep the description under {DESCRIPTION_MAX:,} characters.")
    if spot not in SAFE_SPOTS:
        raise ListingError("meetup_spot", "Pick a campus meetup spot.")
    return {"title": title, "description": description, "price": price, "price_suffix": suffix,
            "category": category, "meetup_spot": spot}


def check_photo(f) -> str:
    """An uploaded file must be a JPG, PNG, GIF or WebP image of 5 MB or less. Returns its extension.
    The project doesn't use Pillow, so this checks the type and extension by hand (like event flyers)."""
    ext = os.path.splitext(getattr(f, "name", "") or "")[1].lower()
    content_type = (getattr(f, "content_type", "") or "").lower()
    if ext not in PHOTO_EXTENSIONS or not content_type.startswith("image/") or content_type == "image/svg+xml":
        raise ListingError("photos", "Photos must be JPG, PNG, GIF or WebP images.")
    size = getattr(f, "size", 0) or 0
    if size == 0:
        raise ListingError("photos", "That photo is empty. Try another one.")
    if size > PHOTO_MAX_BYTES:
        raise ListingError("photos", "Photos can be up to 5 MB each.")
    return ext


def _check_photos(photos: list, existing: int = 0) -> list[str]:
    if existing + len(photos) < PHOTOS_MIN:
        raise ListingError("photos", "Add at least one photo.")
    if existing + len(photos) > PHOTOS_MAX:
        raise ListingError("photos", f"A listing can have up to {PHOTOS_MAX} photos.")
    return [check_photo(f) for f in photos]


def _save_photo(listing: Listing, f, ext: str, order: int) -> ListingPhoto:
    f.name = f"{listing.pk}-{uuid.uuid4().hex[:8]}{ext}"  # never trust the uploaded name
    return ListingPhoto.objects.create(listing=listing, image=f, order=order)


# ---------------------------------------------------------------- creating, editing, deleting

def create_listing(me: User, fields: dict, photos: list) -> Listing:
    """Any student can post. The listing and its photos are saved together or not at all."""
    data = clean_fields(fields)
    exts = _check_photos(photos)
    stamp = now()
    with transaction.atomic():
        listing = Listing.objects.create(seller=me, created_at=stamp, updated_at=stamp, **data)
        for i, (f, ext) in enumerate(zip(photos, exts)):
            _save_photo(listing, f, ext, i)
    return listing


def update_listing(me: User, listing: Listing, fields: dict) -> Listing:
    """The seller edits the details. Photos have their own add/remove actions."""
    _require_seller(me, listing)
    data = clean_fields(fields)
    for k, v in data.items():
        setattr(listing, k, v)
    listing.updated_at = now()
    listing.save(update_fields=[*data, "updated_at"])
    return listing


def delete_listing(me: User, listing: Listing) -> None:
    """The seller removes the listing for good, along with its photo files."""
    _require_seller(me, listing)
    files = [p.image for p in listing.photos.all()]
    with transaction.atomic():
        listing.delete()
        # Only remove files once the rows are really gone.
        transaction.on_commit(lambda: [f.delete(save=False) for f in files])
