"""Market: browse filters, saves, listings, connect-to-message, mark as sold, ratings (spec §8.10, §11.7)."""

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.db import transaction

from accounts.models import User
from accounts.services import ServiceError, blocked_ids, relation, request_connection
from core.constants import LISTING_CATEGORY_ART, SAFE_SPOTS, SPOT_SHORT

from .models import Listing, ListingPhoto, Rating

PRICE_MAX = 500


@dataclass
class MarketFilters:
    areas: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    price_min: int = 0
    price_max: int = PRICE_MAX
    free: bool = False
    move_out: bool = False

    @property
    def under_50(self) -> bool:
        return self.price_max == 50

    @property
    def active(self) -> bool:
        return bool(self.areas or self.categories or self.free or self.price_min > 0 or self.price_max < PRICE_MAX)

    @classmethod
    def from_query(cls, q, move_out: bool = False) -> "MarketFilters":
        def ints(name: str, default: int) -> int:
            try:
                return max(0, min(PRICE_MAX, int(q.get(name, default))))
            except (TypeError, ValueError):
                return default

        f = cls(
            areas=[a for a in q.getlist("area") if a],
            categories=[c for c in q.getlist("cat") if c],
            price_min=ints("min", 0),
            price_max=ints("max", PRICE_MAX),
            free=q.get("free") == "1",
            move_out=move_out,
        )
        if q.get("under50") == "1":
            f.price_max = 50
        return f


def browse(me: User, f: MarketFilters) -> list[Listing]:
    """Available listings that aren't yours, newest first (Move-out mode: Free first, then badged)."""
    qs = (
        Listing.objects.filter(status="available")
        .exclude(seller=me)
        .exclude(seller__in=blocked_ids(me))
        .select_related("seller")
    )
    rows = list(qs)
    out = []
    for item in rows:
        if f.areas and item.area not in f.areas:
            continue
        if f.categories and item.category not in f.categories:
            continue
        if f.free and item.price != 0:
            continue
        if not (f.price_min <= item.price <= f.price_max):
            continue
        out.append(item)
    out.sort(key=lambda x: x.created_at, reverse=True)
    if f.move_out:
        out.sort(key=lambda x: (0 if x.price == 0 else 1 if x.badge else 2))
    return out


def is_saved(me: User, item: Listing) -> bool:
    return item.saved_by.filter(pk=me.pk).exists()


def toggle_save(me: User, item: Listing) -> bool:
    if is_saved(me, item):
        item.saved_by.remove(me)
        return False
    item.saved_by.add(me)
    return True


def saved(me: User) -> list[Listing]:
    hidden = blocked_ids(me)
    return [x for x in me.saved_listings.select_related("seller").order_by("-created_at") if x.seller_id not in hidden]


def mine(me: User) -> list[Listing]:
    return list(me.listings.order_by("status", "-created_at"))


def cta_state(me: User, item: Listing) -> str:
    """'own' | 'sold' | 'connected' | 'pending' | 'none' — listing detail primary action."""
    if item.seller_id == me.pk:
        return "own"
    if item.is_sold:
        return "sold"
    rel = relation(me, item.seller)
    if rel == "connected":
        return "connected"
    if rel in ("sent", "received"):
        return "pending"
    return "none"


def connect_to_message(me: User, item: Listing) -> None:
    """Sends a connection request whose note is about the listing."""
    request_connection(me, item.seller, note=f"About your listing: {item.title}. Is it still available?")


def interested_buyers(item: Listing) -> list[User]:
    """People who messaged about the listing (for 'Who bought it?')."""
    users: dict[str, User] = {}
    for t in item.threads.filter(kind="market").prefetch_related("participants"):
        for u in t.participants.all():
            if u.pk != item.seller_id:
                users[u.pk] = u
    return list(users.values())


# ---------------------------------------------------------------- create / edit

@dataclass
class ListingInput:
    title: str
    price: str
    category: str
    description: str
    meetup_spot: str


def validate_listing(data: ListingInput, photo_count: int, editing: bool = False) -> dict[str, str]:
    errors: dict[str, str] = {}
    if photo_count == 0 and not editing:
        errors["photos"] = "Add at least one photo."
    if not data.title.strip():
        errors["title"] = "Add a title."
    elif len(data.title) > 60:
        errors["title"] = "Keep the title under 60 characters."
    try:
        if data.price.strip() == "" or Decimal(data.price.strip().lstrip("$")) < 0:
            raise InvalidOperation
    except InvalidOperation:
        errors["price"] = "Enter a price. Use 0 for Free."
    if data.category not in LISTING_CATEGORY_ART:
        errors["category"] = "Pick a category."
    if not data.description.strip():
        errors["description"] = "Add a description."
    elif len(data.description) > 1000:
        errors["description"] = "Keep it under 1,000 characters."
    if data.meetup_spot not in SAFE_SPOTS:
        errors["meetup_spot"] = "Pick a campus meetup spot."
    return errors


def save_listing(me: User, data: ListingInput, photos: list, item: Listing | None = None) -> Listing:
    if item is not None and item.seller_id != me.pk:
        raise ServiceError("You can only edit your own listings.")
    for p in photos:
        if p.size > 5 * 1024 * 1024:
            raise ServiceError("Photos can be up to 5 MB each.")
    errors = validate_listing(data, len(photos), editing=item is not None)
    if errors:
        raise ServiceError(next(iter(errors.values())))
    gradient, icon = LISTING_CATEGORY_ART[data.category]
    spot, area = SPOT_SHORT.get(data.meetup_spot, ("O’Neill", "Middle"))
    fields = dict(
        title=data.title.strip(), price=Decimal(data.price.strip().lstrip("$")), category=data.category,
        description=data.description.strip(), meetup_spot=data.meetup_spot, spot=spot, area=area,
        gradient=gradient, icon=icon,
    )
    with transaction.atomic():
        if item is None:
            item = Listing.objects.create(seller=me, photo_count=max(1, len(photos)), **fields)
        else:
            for k, v in fields.items():
                setattr(item, k, v)
            item.save()
        start = item.photos.count()
        for i, p in enumerate(photos[:6]):
            ListingPhoto.objects.create(listing=item, image=p, order=start + i)
    return item


# ---------------------------------------------------------------- sold & ratings

def mark_sold(me: User, item: Listing, buyer: User | None) -> None:
    from messaging.models import Message

    if item.seller_id != me.pk:
        raise ServiceError("Only the seller can mark this as sold.")
    if item.is_sold:
        return
    with transaction.atomic():
        item.status = "sold"
        item.sold_to = buyer
        item.save(update_fields=["status", "sold_to"])
        me.sales += 1
        me.save(update_fields=["sales"])
        if buyer is not None:
            thread = item.threads.filter(kind="market", participants=buyer).first()
            if thread:
                Message.objects.create(thread=thread, sender=me, text=f"{item.title} was marked as sold.", system="sold")
                Message.objects.create(
                    thread=thread, sender=me, text=f"How was buying from {me.name}?", system="rating-request", rating_for=buyer,
                )


def rate(me: User, item: Listing, to_user: User, stars: int) -> Rating:
    if not 1 <= stars <= 5:
        raise ServiceError("Pick 1 to 5 stars.")
    if to_user.pk == me.pk:
        raise ServiceError("You can’t rate yourself.")
    parties = {item.seller_id, item.sold_to_id}
    if me.pk not in parties or to_user.pk not in parties:
        raise ServiceError("Only the buyer and seller can rate this sale.")
    with transaction.atomic():
        r, created = Rating.objects.update_or_create(from_user=me, listing=item, defaults={"to_user": to_user, "stars": stars})
        if created:
            n = to_user.ratings_received.count()
            prev = to_user.rating if to_user.rating is not None else stars
            base = max(n - 1, to_user.sales - 1, 0)
            to_user.rating = round((prev * base + stars) / (base + 1), 1)
            to_user.save(update_fields=["rating"])
        from messaging.models import Message

        Message.objects.filter(thread__listing=item, system="rating-request", rating_for=me).update(rated=True)
    return r


# ---------------------------------------------------------------- page helpers (views)

PER_PAGE = 12
RECENT_KEY = "mkt_recent"


def visible_listing(me: User, item: Listing) -> bool:
    """A listing page is visible unless its seller is blocked either way."""
    return item.seller_id == me.pk or item.seller_id not in blocked_ids(me)


def saved_ids(me: User) -> set[str]:
    return set(me.saved_listings.values_list("pk", flat=True))


def remember_viewed(session, item: Listing) -> None:
    """Desktop Browse preview = the most recently viewed listing (kept in the session)."""
    prev = [x for x in session.get(RECENT_KEY, []) if x != item.pk]
    session[RECENT_KEY] = [item.pk, *prev][:10]


def preview_listing(me: User, session, tiles: list[Listing]) -> Listing | None:
    """Most recently viewed listing, else the newest saved, else the first tile (spec §11.7 [D])."""
    hidden = blocked_ids(me)

    def ok(x: Listing) -> bool:
        return x.status == "available" and x.seller_id != me.pk and x.seller_id not in hidden

    recent = session.get(RECENT_KEY, [])
    if recent:
        by_id = {x.pk: x for x in Listing.objects.filter(pk__in=recent).select_related("seller")}
        for pk in recent:
            x = by_id.get(pk)
            if x is not None and ok(x):
                return x
    for x in saved(me):
        if ok(x):
            return x
    return tiles[0] if tiles else None


def set_move_out(me: User, on: bool) -> None:
    me.move_out_mode = on
    me.save(update_fields=["move_out_mode"])


def alert_free_listing(item: Listing) -> None:
    """Move-out mode = a saved alert for free curb finds (notification kind market)."""
    from accounts.services import notify

    if item.price != 0:
        return
    for u in User.objects.filter(move_out_mode=True).exclude(pk=item.seller_id):
        notify(u, "market_inquiry", f"Free curb find: {item.title}", href=f"/market/{item.pk}",
               actor=item.seller, meta="Move-out mode")


def inquiries_text(item: Listing) -> str:
    n = item.inquiries
    return f"{n} {'inquiry' if n == 1 else 'inquiries'}"
