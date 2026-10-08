"""Search (spec §11.11): case-insensitive substring matching across events, clubs, listings and people.

Respects blocks and privacy; pending or private clubs, invite-only events you can't see and sold
listings are never returned.
"""

from dataclasses import dataclass, field

from accounts.models import User
from accounts.services import blocked_ids, can_see_bio, can_see_major, reason_line, relation
from clubs.models import Club
from events.models import Event
from events.services import visible_events
from market.models import Listing

SCOPES = ("all", "events", "clubs", "market", "people")
# How many of each group the "All" scope shows.
ALL_LIMITS = {"events": 5, "clubs": 5, "market": 4, "people": 5}
MAX_RESULTS = 50


def _hit(q: str, *fields: str | None) -> bool:
    return any(q in (f or "").lower() for f in fields)


def search_events(me: User, q: str) -> list[Event]:
    return [
        e for e in visible_events(me)
        if _hit(q, e.title, e.description, e.place, e.host_name, e.type, e.filter_type)
    ]


def search_clubs(me: User, q: str) -> list[Club]:
    rows = Club.objects.filter(status="approved", privacy="public").order_by("name")
    return [c for c in rows if _hit(q, c.name, c.bio, c.category, c.place, c.location, " ".join(c.interests))]


def search_listings(me: User, q: str) -> list[Listing]:
    rows = (
        Listing.objects.filter(status="available")
        .exclude(seller__in=blocked_ids(me))
        .select_related("seller")
        .order_by("-created_at")
    )
    return [x for x in rows if _hit(q, x.title, x.description, x.category, x.spot, x.meetup_spot)]


def search_people(me: User, q: str) -> list[User]:
    hidden = blocked_ids(me) | {me.pk}
    rows = User.objects.filter(onboarding_complete=True, is_staff=False).exclude(pk__in=hidden).order_by("name")
    out = []
    for u in rows:
        fields = [u.name]
        if can_see_major(me, u):
            fields += [u.major, u.second_major, u.minor]
        if can_see_bio(me, u):
            fields += [u.bio, " ".join(u.interests)]
        if _hit(q, *fields):
            out.append(u)
    return out


@dataclass
class PersonHit:
    user: User
    rel: str
    reason: str


@dataclass
class ClubHit:
    club: Club
    member: bool
    requested: bool


@dataclass
class Results:
    q: str
    scope: str
    events: list[Event] = field(default_factory=list)
    clubs: list[ClubHit] = field(default_factory=list)
    listings: list[tuple[Listing, bool]] = field(default_factory=list)  # (listing, saved)
    people: list[PersonHit] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not (self.events or self.clubs or self.listings or self.people)


def search(me: User, q: str, scope: str = "all") -> Results:
    q = (q or "").strip()
    scope = scope if scope in SCOPES else "all"
    res = Results(q=q, scope=scope)
    if not q:
        return res
    needle = q.lower()

    def cap(name: str) -> int:
        return ALL_LIMITS[name] if scope == "all" else MAX_RESULTS

    if scope in ("all", "events"):
        res.events = search_events(me, needle)[: cap("events")]
    if scope in ("all", "clubs"):
        from clubs.services import has_requested, is_member

        res.clubs = [ClubHit(c, is_member(me, c), has_requested(me, c)) for c in search_clubs(me, needle)[: cap("clubs")]]
    if scope in ("all", "market"):
        saved = set(me.saved_listings.values_list("pk", flat=True))
        res.listings = [(x, x.pk in saved) for x in search_listings(me, needle)[: cap("market")]]
    if scope in ("all", "people"):
        res.people = [PersonHit(u, relation(me, u), reason_line(me, u)) for u in search_people(me, needle)[: cap("people")]]
    return res
