"""Marketplace rules. Views and actions call these and never check ownership themselves.

Who can do what:
    any student   browse and search, open a listing, post a listing, save someone else's listing,
                  message the seller (or ask to connect first)
    the seller    + edit, delete, add or remove photos, mark sold, relist

Every listing needs a title, a description, a price (0 = Free), a category, a campus safe
meetup spot and 1 to 6 photos (images, 4 MB or less each). Sold listings leave Browse but stay
viewable, because profiles link to them. Listings from people with a block either way are hidden.
"""

import os
import uuid
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Prefetch, Q, QuerySet

from accounts.models import ConnectionRequestLog, User
from accounts.services import ServiceError, are_connected, blocked_ids, relation, request_connection
from core.clock import now
from messaging.models import Message, Thread
from messaging.services import dm_with, send
from core.constants import SAFE_SPOTS

from . import moderation
from .models import AVAILABLE, CATEGORIES, SOLD, Listing, ListingPhoto, SavedListing

TITLE_MAX, DESCRIPTION_MAX, SUFFIX_MAX = 60, 1000, 20
PRICE_MAX = Decimal("10000")  # catches typos like $50000; Browse's slider only goes to $500
PHOTOS_MIN, PHOTOS_MAX = 1, 6
PHOTO_MAX_BYTES = 4 * 1024 * 1024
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
    # Items that aren't allowed (weapons, drugs, …) are refused here, before anything is saved,
    # for new listings and edits alike (market/moderation.py).
    problem = moderation.check({"title": title, "description": description, "price_suffix": suffix})
    if problem:
        raise ListingError(problem.field, problem.message)
    return {"title": title, "description": description, "price": price, "price_suffix": suffix,
            "category": category, "meetup_spot": spot}


def check_photo(f) -> str:
    """An uploaded file must be a JPG, PNG, GIF or WebP image of 4 MB or less. Returns its extension.
    The project doesn't use Pillow, so this checks the type and extension by hand (like event flyers)."""
    ext = os.path.splitext(getattr(f, "name", "") or "")[1].lower()
    content_type = (getattr(f, "content_type", "") or "").lower()
    if ext not in PHOTO_EXTENSIONS or not content_type.startswith("image/") or content_type == "image/svg+xml":
        raise ListingError("photos", "Photos must be JPG, PNG, GIF or WebP images.")
    size = getattr(f, "size", 0) or 0
    if size == 0:
        raise ListingError("photos", "That photo is empty. Try another one.")
    if size > PHOTO_MAX_BYTES:
        raise ListingError("photos", "Photos can be up to 4 MB each.")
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


# ---------------------------------------------------------------- photos

def add_photo(me: User, listing: Listing, f) -> ListingPhoto:
    """The seller adds one more photo (up to 6). It goes at the end; the first photo stays the cover."""
    _require_seller(me, listing)
    with transaction.atomic():
        listing = Listing.objects.select_for_update().get(pk=listing.pk)  # one add at a time per listing
        existing = listing.photos.count()
        [ext] = _check_photos([f], existing=existing)
        last = listing.photos.order_by("-order").values_list("order", flat=True).first()
        p = _save_photo(listing, f, ext, (last if last is not None else -1) + 1)
        Listing.objects.filter(pk=listing.pk).update(updated_at=now())
    return p


def remove_photo(me: User, listing: Listing, photo_id: int) -> None:
    """The seller removes a photo. The last one can't go, since every listing needs a photo.
    Removing the cover makes the next photo the cover."""
    _require_seller(me, listing)
    with transaction.atomic():
        listing = Listing.objects.select_for_update().get(pk=listing.pk)
        p = listing.photos.filter(pk=photo_id).first()
        if p is None:
            raise ServiceError("That photo isn’t there anymore.")
        if listing.photos.count() <= PHOTOS_MIN:
            raise ListingError("photos", "Every listing needs at least one photo. Add another before removing this one.")
        image = p.image
        p.delete()
        for i, rest in enumerate(listing.photos.order_by("order", "pk")):  # close the gap: 0, 1, 2…
            if rest.order != i:
                rest.order = i
                rest.save(update_fields=["order"])
        Listing.objects.filter(pk=listing.pk).update(updated_at=now())
        transaction.on_commit(lambda: image.delete(save=False))


# ---------------------------------------------------------------- sold and relist

def mark_sold(me: User, listing: Listing, buyer: User | None = None) -> Listing:
    """The seller marks the listing sold. "Who bought it?" is a Turma student or None
    ("Someone not on Turma"). Sold listings leave Browse but stay on the seller's profile."""
    _require_seller(me, listing)
    if listing.is_sold:
        raise ServiceError("This listing is already marked as sold.")
    if buyer is not None:
        if buyer.pk == me.pk:
            raise ServiceError("You can’t be the buyer of your own listing.")
        if buyer.pk in blocked_ids(me):
            raise ServiceError("Pick someone else, or “Someone not on Turma”.")
    stamp = now()
    listing.status, listing.sold_to, listing.sold_at, listing.updated_at = SOLD, buyer, stamp, stamp
    listing.save(update_fields=["status", "sold_to", "sold_at", "updated_at"])
    return listing


def relist(me: User, listing: Listing) -> Listing:
    """The seller puts a sold listing back up (the sale fell through). It returns to Browse."""
    _require_seller(me, listing)
    if not listing.is_sold:
        raise ServiceError("This listing is already available.")
    listing.status, listing.sold_to, listing.sold_at, listing.updated_at = AVAILABLE, None, None, now()
    listing.save(update_fields=["status", "sold_to", "sold_at", "updated_at"])
    return listing


# ---------------------------------------------------------------- saved listings

def save_listing(me: User, listing: Listing) -> None:
    """Save someone else's available listing to come back to. Saving twice is harmless."""
    if is_seller(me, listing):
        raise ServiceError("You can’t save your own listing.")
    if not visible(me, listing):
        raise ServiceError("This listing isn’t available.")
    if SavedListing.objects.filter(user=me, listing=listing).exists():
        return
    if listing.is_sold:
        raise ServiceError("This listing has already sold.")
    SavedListing.objects.get_or_create(user=me, listing=listing)


def unsave_listing(me: User, listing: Listing) -> None:
    """Remove a listing from my saved ones. Harmless if it wasn't saved."""
    SavedListing.objects.filter(user=me, listing=listing).delete()


def is_saved(me: User, listing: Listing) -> bool:
    return SavedListing.objects.filter(user=me, listing=listing).exists()


def saved_ids(me: User) -> set[str]:
    """Ids of every listing I saved (for marking saved listings on Browse)."""
    return set(SavedListing.objects.filter(user=me).values_list("listing_id", flat=True))


def saved_by(me: User) -> list[Listing]:
    """My saved listings, most recently saved first. Sold ones stay (status "sold"); listings
    from someone with a block either way are left out. Only ever shown to `me`."""
    order = list(SavedListing.objects.filter(user=me).order_by("-created_at", "-pk").values_list("listing_id", flat=True))
    rows = {x.pk: x for x in with_photos(Listing.objects.filter(pk__in=order).exclude(seller_id__in=blocked_ids(me)))}
    return [rows[i] for i in order if i in rows]


# ---------------------------------------------------------------- contacting the seller

def contact_seller(me: User, listing: Listing, text: str) -> tuple[Thread | None, str]:
    """"Message seller" / "Connect to message". Returns (thread, "sent") when the message went into
    our one direct chat, tagged with this listing, or (None, "requested") when we weren't connected
    and a connection request carrying the message as its note went to the seller instead.
    If the seller already asked to connect with me, sending accepts that and messages them."""
    text = text.strip()
    if is_seller(me, listing):
        raise ServiceError("That’s your listing.")
    if not visible(me, listing):
        raise ServiceError("This listing isn’t available.")
    if listing.is_sold:
        raise ServiceError("This listing has already sold.")
    if not text:
        raise ServiceError("Write a message first.")
    seller = listing.seller
    rel = relation(me, seller)
    if rel == "sent":
        raise ServiceError("Your connection request is still pending. You can message once they accept.")
    if rel != "connected":
        request_connection(me, seller, note=f"About “{listing.title}”: {text}", listing_id=listing.pk)
        if not are_connected(me, seller):  # demo students accept right away
            return None, "requested"
    t = dm_with(me, seller)
    send(me, t, text, listing=listing)
    return t, "sent"


def _recent_contact_ids(
    messages: QuerySet[Message], requests: QuerySet[ConnectionRequestLog],
    message_field: str, request_field: str,
) -> list[str]:
    """Merge message and request history, newest first, keeping each ID once."""
    message_rows = messages.order_by().values_list(message_field, "created_at", "pk")
    request_rows = requests.order_by().values_list(request_field, "created_at", "pk")
    contacts = message_rows.union(request_rows, all=True).order_by("-created_at", "-pk", message_field)
    return list(dict.fromkeys(contact_id for contact_id, _, _ in contacts))


def pursued_by(me: User) -> list[Listing]:
    """Listings I contacted sellers about, including sold listings and excluding blocked sellers."""
    messages = Message.objects.filter(sender=me, listing__isnull=False).exclude(listing__seller=me)
    requests = ConnectionRequestLog.objects.filter(user=me, listing__isnull=False)
    order = _recent_contact_ids(messages, requests, "listing_id", "listing_id")
    rows = {x.pk: x for x in with_photos(Listing.objects.filter(pk__in=order).exclude(seller_id__in=blocked_ids(me)))}
    return [rows[i] for i in order if i in rows]


def inquirers(listing: Listing) -> list[User]:
    """Buyers who contacted the seller about this listing, most recently first."""
    messages = Message.objects.filter(listing=listing)
    requests = ConnectionRequestLog.objects.filter(listing=listing)
    order = _recent_contact_ids(messages, requests, "sender_id", "user_id")
    hidden = blocked_ids(listing.seller) | {listing.seller_id}
    buyers = User.objects.filter(pk__in=order).exclude(pk__in=hidden)
    rows = {buyer.pk: buyer for buyer in buyers}
    return [rows[buyer_id] for buyer_id in order if buyer_id in rows]


def is_pursued(me: User, listing: Listing) -> bool:
    return (
        Message.objects.filter(sender=me, listing=listing).exists()
        or ConnectionRequestLog.objects.filter(user=me, listing=listing).exists()
    )


# ---------------------------------------------------------------- browse

PRICE_FILTER_MAX = 500  # the slider's top; "$500" there means "and up"
PER_PAGE = 24
SORTS = {"newest": ("-created_at", "-pk"), "price_low": ("price", "-created_at", "-pk"),
         "price_high": ("-price", "-created_at", "-pk")}


@dataclass
class Filters:
    q: str = ""
    categories: tuple[str, ...] = ()
    price_min: int = 0
    price_max: int = PRICE_FILTER_MAX
    free: bool = False
    sort: str = "newest"
    page: int = 1

    @property
    def active(self) -> bool:
        """A search or filter is narrowing the results (sort and page don't count)."""
        return bool(self.q or self.categories or self.free or self.price_min > 0
                    or self.price_max < PRICE_FILTER_MAX)

    @classmethod
    def from_query(cls, q) -> "Filters":
        """From a GET query (?q=&category=Bikes&category=Tickets&min=&max=&free=1&sort=&page=).
        Anything unknown or out of range falls back to the default instead of failing."""
        def number(name: str, default: int, low: int, high: int) -> int:
            try:
                return max(low, min(high, int(q.get(name, default))))
            except (TypeError, ValueError):
                return default

        lo = number("min", 0, 0, PRICE_FILTER_MAX)
        hi = number("max", PRICE_FILTER_MAX, 0, PRICE_FILTER_MAX)
        sort = q.get("sort", "newest")
        return cls(
            q=" ".join(q.get("q", "").split())[:60],
            categories=tuple(dict.fromkeys(c for c in q.getlist("category") if c in CATEGORIES)),
            price_min=min(lo, hi), price_max=max(lo, hi),
            free=q.get("free") == "1",
            sort=sort if sort in SORTS else "newest",
            page=number("page", 1, 1, 10_000),
        )


def browse(me: User, f: Filters | None = None) -> tuple[list[Listing], bool]:
    """Available listings that aren't mine and aren't from someone with a block, filtered and sorted
    in the database. Returns one page and whether there are more."""
    f = f or Filters()
    qs = Listing.objects.filter(status=AVAILABLE).exclude(seller=me).exclude(seller_id__in=blocked_ids(me))
    if f.q:
        qs = qs.filter(_search(f.q))
    if f.categories:
        qs = qs.filter(category__in=f.categories)
    if f.free:
        qs = qs.filter(price=0)
    else:
        if f.price_min:
            qs = qs.filter(price__gte=f.price_min)
        if f.price_max < PRICE_FILTER_MAX:
            qs = qs.filter(price__lte=f.price_max)
    start = (f.page - 1) * PER_PAGE
    rows = list(with_photos(qs.order_by(*SORTS[f.sort]))[start:start + PER_PAGE + 1])
    return rows[:PER_PAGE], len(rows) > PER_PAGE


def _search(text: str) -> Q:
    """Every word must appear in the title or the description ("mini fridge" finds "Mini-fridge")."""
    cond = Q()
    for word in text.split():
        cond &= Q(title__icontains=word) | Q(description__icontains=word)
    return cond
