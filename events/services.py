"""Event rules: who can see and manage an event, create/edit/delete, RSVP with a capacity
waitlist, filtering and the per-viewer data the pages need.

Views and actions only gather input and render; every rule lives here. See
docs/events-backend-handoff.txt for the API tour.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, F, Q, QuerySet, prefetch_related_objects

from accounts.models import User
from accounts.services import ServiceError, blocked_ids, connected_ids, notify
from core.clock import now
from core.fmt import et, price_text, start_of_day, today, week_bounds
from core.interests import INTERESTS

from .hosting import directory
from .models import CONNECTIONS, MAX_EVENT_TAGS, MEMBERS, PUBLIC, RSVP, VISIBILITY_CHOICES, Event, WaitlistEntry

MAX_FLYER_BYTES = 4 * 1024 * 1024
MAX_PRICE = Decimal("10000")
LATEST_START = time(22, 30)  # events start by 10:30pm Boston time and end the same day
# How far back the "Past" lists and the calendar look. Older events (and their RSVPs) are kept for
# analytics; strip_expired_flyers() only deletes their flyer images to save storage.
PAST_WINDOW = timedelta(days=30)
STRIP_EVERY = timedelta(hours=1)  # how often strip_flyers_if_due() actually runs, per process
VISIBILITIES = {v for v, _ in VISIBILITY_CHOICES}


class EventValidationError(ServiceError):
    """Raised by create/update with every field error at once: {field: message}."""

    def __init__(self, errors: dict[str, str]):
        self.errors = errors
        super().__init__(next(iter(errors.values())))


# ---------------------------------------------------------------- permissions & visibility

def _managed_club_ids(me: User) -> set[str]:
    return {h.id for h in directory().postable_hosts(me)}


def can_manage(me: User, ev: Event) -> bool:
    """The creator, or anyone allowed to post for the host club (club officer/admin, group creator)."""
    if ev.created_by_id == me.pk:
        return True
    return bool(ev.host_club_id) and directory().can_post_for(me, ev.host_club_id)


def visible_events(me: User, *, upcoming_only: bool = True) -> QuerySet[Event]:
    """Every event `me` may see, annotated with `going_count`.

    Public events are visible to everyone; "connections" events to the creator's accepted
    connections; "members" events to the host club's members. The creator and the host club's
    managers always see their own events. Events created by someone either of you blocked are hidden.
    """
    clubs = directory().member_club_ids(me) | _managed_club_ids(me)
    rule = (
        Q(visibility=PUBLIC)
        | Q(created_by=me)
        | Q(visibility=CONNECTIONS, created_by_id__in=connected_ids(me))
        | Q(host_club_id__in=clubs)
    )
    qs = (Event.objects.select_related("created_by").filter(rule)
          .exclude(created_by_id__in=blocked_ids(me))
          .annotate(going_count=Count("rsvps", distinct=True)))
    if upcoming_only:
        qs = qs.filter(end__gt=now())
    return qs.order_by("start", "pk")


def can_see(me: User, ev: Event) -> bool:
    return visible_events(me, upcoming_only=False).filter(pk=ev.pk).exists()


def get_visible(me: User, event_id: str) -> Event | None:
    return visible_events(me, upcoming_only=False).filter(pk=event_id).first()


def host_name(ev: Event) -> str:
    """The club/group name when posted under one (and the clubs feature knows it), else the student."""
    if ev.host_club_id:
        name = directory().club_name(ev.host_club_id)
        if name:
            return name
    return ev.created_by.name


# ---------------------------------------------------------------- queries for pages

def _in_past_window(qs: QuerySet[Event]) -> QuerySet[Event]:
    """Events that ended within PAST_WINDOW, the most recent first."""
    t = now()
    return qs.filter(end__lte=t, end__gt=t - PAST_WINDOW).order_by("-start", "-pk")


def past_events(me: User) -> QuerySet[Event]:
    """Every event `me` may see that ended within the last 30 days (PAST_WINDOW), newest first."""
    return _in_past_window(visible_events(me, upcoming_only=False))


def upcoming_for_user(viewer: User, user: User) -> list[Event]:
    """Profile "Upcoming events": what `user` RSVP'd to or is hosting (events they posted, including
    ones posted under a club), not yet over, soonest first, limited to what `viewer` can see.
    On your own profile it also has the events you're waitlisted for (as My Events does); a
    waitlist spot is never shown to anyone else."""
    going = RSVP.objects.filter(user=user).values("event_id")
    rule = Q(pk__in=going) | Q(created_by=user)
    if viewer.pk == user.pk:
        rule |= Q(pk__in=WaitlistEntry.objects.filter(user=user).values("event_id"))
    return list(visible_events(viewer).filter(rule))


def past_for_user(viewer: User, user: User) -> list[Event]:
    """Profile "Past events": what `user` RSVP'd to or hosted (posted, including under a club) that
    ended in the last 30 days, newest first, limited to what `viewer` can see."""
    going = RSVP.objects.filter(user=user).values("event_id")
    return list(past_events(viewer).filter(Q(pk__in=going) | Q(created_by=user)))


def hosted_events(me: User, *, upcoming_only: bool = True) -> list[Event]:
    """Events `me` created or can manage through a club/group."""
    rule = Q(created_by=me) | Q(host_club_id__in=_managed_club_ids(me))
    return list(visible_events(me, upcoming_only=upcoming_only).filter(rule))


def events_for_club(me: User, club_id: str, *, upcoming_only: bool = True) -> list[Event]:
    """A club/group page's events, as `me` may see them."""
    return list(visible_events(me, upcoming_only=upcoming_only).filter(host_club_id=club_id))


def attendees(me: User, ev: Event) -> list[User]:
    """Who's going, oldest RSVP first, minus anyone either of you blocked."""
    return list(User.objects.filter(rsvps__event=ev).exclude(pk__in=blocked_ids(me)).order_by("rsvps__created_at"))


def friends_going(me: User, ev: Event) -> list[User]:
    ids = connected_ids(me) - blocked_ids(me)
    return list(User.objects.filter(pk__in=ids, rsvps__event=ev).order_by("name"))


def is_going(me: User, ev: Event) -> bool:
    return ev.rsvps.filter(user=me).exists()


def waitlist_position(me: User, ev: Event) -> int | None:
    """1-based place in line, or None when not waitlisted."""
    ids = list(ev.waitlist.values_list("user_id", flat=True))
    return ids.index(me.pk) + 1 if me.pk in ids else None


@dataclass
class Guest:
    user: User
    at: datetime                 # when they RSVP'd or joined the waitlist
    position: int | None = None  # place on the waitlist, the same number waitlist_position() gives them


@dataclass
class GuestList:
    """The guest list and waitlist a manager sees on the event page (#55)."""

    going: list[Guest]
    waitlist: list[Guest]
    # Students either side blocked are counted but not named, so "Going · N" still matches the total.
    hidden_going: int = 0
    hidden_waitlist: int = 0

    @property
    def going_count(self) -> int:
        return len(self.going) + self.hidden_going

    @property
    def waitlist_count(self) -> int:
        return len(self.waitlist) + self.hidden_waitlist


def guest_list(me: User, ev: Event) -> GuestList | None:
    """Who's going (oldest RSVP first) and who's waiting, for the event's managers only: the
    creator, or a current officer/president of the host club (can_manage). Everyone else gets None,
    so no page or response can show it to them."""
    if not can_manage(me, ev):
        return None
    hidden = blocked_ids(me)
    out = GuestList(going=[], waitlist=[])
    for r in ev.rsvps.select_related("user").order_by("created_at", "id"):
        if r.user_id in hidden:
            out.hidden_going += 1
        else:
            out.going.append(Guest(r.user, r.created_at))
    for place, w in enumerate(ev.waitlist.select_related("user"), start=1):
        if w.user_id in hidden:
            out.hidden_waitlist += 1
        else:
            out.waitlist.append(Guest(w.user, w.created_at, place))
    return out


@dataclass
class Attendance:
    """Who's going, as the event page shows it to anyone who doesn't manage the event (#25): the
    viewer's connections by name, everyone else only as a number."""

    connections: list[User]
    others: int  # going students who aren't the viewer, a connection or blocked either way


def attendance(me: User, ev: Event) -> Attendance:
    """Only RSVPs count (never the waitlist). The viewer is left out of both, since the RSVP button
    already shows their status, and blocked students are left out of both, so they can't be
    named or inferred."""
    hidden = blocked_ids(me)
    friends = connected_ids(me) - hidden
    going = set(ev.rsvps.values_list("user_id", flat=True))
    names = list(User.objects.filter(pk__in=going & friends).order_by("name"))
    others = len(going - friends - hidden - {me.pk})
    return Attendance(names, others)


def rsvp_state(me: User, ev: Event) -> str:
    """'past' | 'host' | 'going' | 'waitlist' | 'full' | 'open' (checked in that order)."""
    return _state(me, ev, lambda: is_going(me, ev), lambda: ev.waitlist.filter(user=me).exists())


def _state(me: User, ev: Event, going, waiting) -> str:
    """rsvp_state() with the two lookups passed in (callables, asked only when needed)."""
    if ev.is_past:
        return "past"
    if ev.created_by_id == me.pk:
        return "host"
    if going():
        return "going"
    if waiting():
        return "waitlist"
    return "full" if ev.is_full else "open"


def price_line(ev: Event) -> str:
    """'Free', '$5 · Bring cash', '$5 · 12 spots left'."""
    parts = [price_text(float(ev.price))]
    if ev.price_note:
        parts.append(ev.price_note)
    if ev.capacity is not None:
        parts.append(f"{ev.spots_left} spot{'s' if ev.spots_left != 1 else ''} left")
    return " · ".join(parts)


@dataclass
class EventCard:
    """Everything a list row or detail page needs for one viewer."""

    event: Event
    state: str
    can_manage: bool
    host_name: str
    going: int
    spots_left: int | None
    waitlist_position: int | None
    friends_going: list[User] = field(default_factory=list)  # connections going, latest RSVP first

    @property
    def price_line(self) -> str:
        return price_line(self.event)


def card(me: User, ev: Event) -> EventCard:
    return cards(me, [ev])[0]


def cards(me: User, events) -> list[EventCard]:
    """card() for a whole page of events in a fixed number of queries, however many events there
    are (#54): RSVPs, waitlist places, connections going, managed clubs and club names are each
    read once for the page."""
    events = list(events)
    if not events:
        return []
    ids = [ev.pk for ev in events]
    prefetch_related_objects(events, "created_by")
    uncounted = [ev for ev in events if getattr(ev, "going_count", None) is None]
    if uncounted:
        counts = dict(RSVP.objects.filter(event__in=uncounted).order_by().values_list("event_id").annotate(n=Count("id")))
        for ev in uncounted:
            ev.going_count = counts.get(ev.pk, 0)

    going = set(RSVP.objects.filter(user=me, event_id__in=ids).values_list("event_id", flat=True))
    waiting = set(WaitlistEntry.objects.filter(user=me, event_id__in=ids).values_list("event_id", flat=True))
    places: dict[str, int] = {}
    if waiting:
        lines = defaultdict(list)
        for event_id, user_id in WaitlistEntry.objects.filter(event_id__in=waiting).values_list("event_id", "user_id"):
            lines[event_id].append(user_id)  # in waitlist order (WaitlistEntry.Meta.ordering)
        places = {event_id: lines[event_id].index(me.pk) + 1 for event_id in waiting}

    friends: dict[str, list[User]] = defaultdict(list)
    friend_ids = connected_ids(me) - blocked_ids(me)
    if friend_ids:
        rsvps = RSVP.objects.filter(event_id__in=ids, user_id__in=friend_ids).select_related("user")
        for r in rsvps.order_by("-created_at", "-id"):
            friends[r.event_id].append(r.user)

    club_ids = {ev.host_club_id for ev in events if ev.host_club_id}
    managed = _managed_club_ids(me) if club_ids else set()
    names = _club_names(club_ids)

    out = []
    for ev in events:
        state = _state(me, ev, lambda: ev.pk in going, lambda: ev.pk in waiting)
        out.append(EventCard(
            event=ev, state=state,
            can_manage=ev.created_by_id == me.pk or ev.host_club_id in managed,
            host_name=names.get(ev.host_club_id or "") or ev.created_by.name,
            going=ev.going, spots_left=ev.spots_left,
            waitlist_position=places.get(ev.pk) if state == "waitlist" else None,
            friends_going=friends.get(ev.pk, []),
        ))
    return out


def _club_names(club_ids: set[str]) -> dict[str, str]:
    """Host club names in one query when the clubs feature offers club_names(), else one each."""
    if not club_ids:
        return {}
    d = directory()
    many = getattr(d, "club_names", None)
    return many(club_ids) if many else {cid: d.club_name(cid) for cid in club_ids}


# ---------------------------------------------------------------- create / edit / delete

@dataclass
class EventInput:
    title: str = ""
    description: str = ""
    start: datetime | None = None
    end: datetime | None = None
    location: str = ""
    interest_tags: list[str] = field(default_factory=list)
    price: Decimal = Decimal("0")
    price_note: str = ""
    capacity: int | None = None
    visibility: str = PUBLIC
    host_club_id: str | None = None
    flyer: object | None = None  # an UploadedFile, or None to leave it unchanged


def clean_tags(tags) -> list[str]:
    """Known interest labels only, in order, without duplicates."""
    out: list[str] = []
    for t in tags or []:
        if t in INTERESTS and t not in out:
            out.append(t)
    return out


def validate_event(me: User, data: EventInput, existing: Event | None = None) -> dict[str, str]:
    """All field errors at once ({} when valid). `existing` is the event being edited."""
    errors: dict[str, str] = {}
    data.title = (data.title or "").strip()
    data.description = (data.description or "").strip()
    data.location = (data.location or "").strip()
    data.price_note = (data.price_note or "").strip()
    data.host_club_id = (data.host_club_id or "").strip() or None

    if not data.title:
        errors["title"] = "Give your event a title."
    elif len(data.title) > 80:
        errors["title"] = "Keep the title under 80 characters."
    if len(data.description) > 1000:
        errors["description"] = "Keep the description under 1,000 characters."
    if not data.location:
        errors["location"] = "Add where it’s happening."
    elif len(data.location) > 120:
        errors["location"] = "Keep the location under 120 characters."

    if data.start is None:
        errors["start"] = "Pick a start time."
    if data.end is None:
        errors["end"] = "Pick an end time."
    if data.start and data.end and data.end <= data.start:
        errors["end"] = "End time must be after the start."
    elif data.start and data.end and et(data.end).date() != et(data.start).date():
        errors["end"] = "Events must end on the same day they start."
    if data.start and et(data.start).time() > LATEST_START:
        errors["start"] = "Events can start at 10:30 PM at the latest."
    start_changed = existing is None or (data.start and data.start != existing.start)
    if data.start and start_changed and data.start <= now():
        errors["start"] = "Start time must be in the future."

    tags = clean_tags(data.interest_tags)
    if any(t not in INTERESTS for t in data.interest_tags or []):
        errors["interest_tags"] = "Pick tags from the interest list."
    elif not tags:
        errors["interest_tags"] = "Pick at least one interest tag."
    elif len(tags) > MAX_EVENT_TAGS:
        errors["interest_tags"] = f"Pick up to {MAX_EVENT_TAGS} interest tags."
    data.interest_tags = tags

    if data.price is None or data.price < 0 or data.price >= MAX_PRICE:
        errors["price"] = "Enter a price between $0 and $9,999."
    if len(data.price_note) > 60:
        errors["price_note"] = "Keep the price note under 60 characters."

    if data.capacity is not None:
        if data.capacity < 1:
            errors["capacity"] = "Capacity must be at least 1, or left blank for no limit."
        elif existing is not None and data.capacity < existing.rsvps.count():
            errors["capacity"] = f"{existing.rsvps.count()} people are already going. Capacity can’t be lower."

    if data.visibility not in VISIBILITIES:
        errors["visibility"] = "Pick who can see this event."
    elif data.visibility == MEMBERS and not data.host_club_id:
        errors["visibility"] = "Members-only events must be posted under a club or group."

    old_host = existing.host_club_id if existing else None
    if data.host_club_id != old_host:
        if data.host_club_id and not directory().can_post_for(me, data.host_club_id):
            errors["host_club_id"] = "You can’t post events for that club or group."
        elif not data.host_club_id and existing is not None and existing.created_by_id != me.pk:
            errors["host_club_id"] = "Only the student who created this event can make it personal."

    flyer = data.flyer
    if flyer is not None:
        if getattr(flyer, "size", 0) > MAX_FLYER_BYTES:
            errors["flyer"] = "Flyers must be 4 MB or smaller."
        elif not (getattr(flyer, "content_type", "") or "").startswith("image/"):
            errors["flyer"] = "Flyers must be an image."
    return errors


EVENT_FIELDS = ("title", "description", "start", "end", "location", "interest_tags", "price",
           "price_note", "capacity", "visibility", "host_club_id")


def create_event(me: User, data: EventInput) -> Event:
    errors = validate_event(me, data)
    if errors:
        raise EventValidationError(errors)
    ev = Event(created_by=me, **{f: getattr(data, f) for f in EVENT_FIELDS})
    if data.flyer is not None:
        ev.flyer = data.flyer
    ev.save()
    return ev


def update_event(me: User, ev: Event, data: EventInput) -> tuple[Event, list[User]]:
    """Edit an event. Returns (event, students promoted off the waitlist by a higher capacity)."""
    if not can_manage(me, ev):
        raise ServiceError("You can’t edit this event.")
    with transaction.atomic():
        locked = Event.objects.select_for_update().get(pk=ev.pk)
        errors = validate_event(me, data, existing=locked)
        if errors:
            raise EventValidationError(errors)
        for f in EVENT_FIELDS:
            setattr(locked, f, getattr(data, f))
        if data.flyer is not None:
            if locked.flyer:
                locked.flyer.delete(save=False)
            locked.flyer = data.flyer
        locked.updated_at = now()
        locked.save()
        promoted = _fill_seats(locked)
    return locked, promoted


def delete_event(me: User, ev: Event) -> None:
    if not can_manage(me, ev):
        raise ServiceError("You can’t delete this event.")
    if ev.flyer:
        ev.flyer.delete(save=False)
    ev.delete()  # RSVPs and waitlist entries cascade


# ---------------------------------------------------------------- RSVP + waitlist

def _fill_seats(ev: Event) -> list[User]:
    """Move students from the front of the waitlist into open seats. Call inside a transaction
    holding the event row lock."""
    if ev.end <= now():
        return []
    promoted = []
    going = ev.rsvps.count()
    for entry in ev.waitlist.select_related("user"):
        if ev.capacity is not None and going >= ev.capacity:
            break
        if not can_see(entry.user, ev):
            entry.delete()
            continue
        RSVP.objects.get_or_create(event=ev, user=entry.user)
        entry.delete()
        promoted.append(entry.user)
        notify(entry.user, "event_promoted", f"A spot opened up: you’re going to {ev.title}", href=f"/events/{ev.pk}")
        going += 1
    return promoted


def rsvp(me: User, ev: Event) -> str:
    """RSVP `me`. Returns "going", or "waitlist" when the event is at capacity. Repeating is harmless."""
    with transaction.atomic():
        ev = Event.objects.select_for_update().filter(pk=ev.pk).first()
        if ev is None or not can_see(me, ev):
            raise ServiceError("This event isn’t available.")
        if ev.is_past:
            raise ServiceError("This event has already ended.")
        if ev.created_by_id == me.pk:
            raise ServiceError("You’re hosting this event.")
        if ev.rsvps.filter(user=me).exists():
            return "going"
        if ev.waitlist.filter(user=me).exists():
            return "waitlist"
        if ev.capacity is not None and ev.rsvps.count() >= ev.capacity:
            WaitlistEntry.objects.create(event=ev, user=me)
            _notify_host(ev, me, f"{me.name} joined the waitlist for {ev.title}")
            return "waitlist"
        RSVP.objects.create(event=ev, user=me)
        _notify_host(ev, me, f"{me.name} is going to {ev.title}")
        return "going"


def _notify_host(ev: Event, student: User, text: str) -> None:
    """Tell the event's creator about a new RSVP or waitlist entry (spec §8). Names the student as
    "First L." only; notify() skips blocked pairs and the creator's own actions."""
    notify(ev.created_by, "event_rsvp", text, href=f"/events/{ev.pk}", actor=student)


def cancel_rsvp(me: User, ev: Event) -> User | None:
    """Leave the guest list or the waitlist. Returns the student promoted into the freed seat, if any."""
    with transaction.atomic():
        ev = Event.objects.select_for_update().filter(pk=ev.pk).first()
        if ev is None:
            return None
        removed, _ = RSVP.objects.filter(event=ev, user=me).delete()
        if removed:
            promoted = _fill_seats(ev)
            return promoted[0] if promoted else None
        WaitlistEntry.objects.filter(event=ev, user=me).delete()
        return None


def strip_expired_flyers() -> int:
    """Delete the flyer image of every event that ended more than PAST_WINDOW ago. The event,
    its RSVPs and waitlist entries are kept (analytics reads them). Returns how many flyers
    were removed."""
    old = Event.objects.filter(end__lte=now() - PAST_WINDOW).exclude(flyer="")
    count = 0
    for ev in old.iterator():
        ev.flyer.delete(save=False)
        # update() rather than save(): don't bump updated_at or rerun model validation.
        Event.objects.filter(pk=ev.pk).update(flyer="")
        count += 1
    return count


_last_strip: datetime | None = None


def strip_flyers_if_due() -> int:
    """strip_expired_flyers(), at most once per STRIP_EVERY in this process (see events.middleware).
    Returns how many flyers were removed (0 when it wasn't due)."""
    global _last_strip
    t = now()
    if _last_strip is not None and _last_strip <= t < _last_strip + STRIP_EVERY:
        return 0
    _last_strip = t
    return strip_expired_flyers()


def reset_strip_timer() -> None:
    """Tests only: make the next strip_flyers_if_due() run."""
    global _last_strip
    _last_strip = None


def release_inaccessible_rsvps(events: QuerySet[Event], *students: User) -> None:
    """Release upcoming RSVPs and waitlist entries after an access change, in its transaction."""
    # Lock affected events even if no RSVP exists yet, so a concurrent RSVP rechecks access.
    for event in events.filter(end__gt=now()).order_by("pk").select_for_update():
        for student in students:
            if student.pk == event.created_by_id:
                continue
            enrolled = event.rsvps.filter(user=student).exists() or event.waitlist.filter(user=student).exists()
            if enrolled and not can_see(student, event):
                cancel_rsvp(student, event)


def release_user(user: User) -> None:
    """Account deletion: give up every upcoming seat so the waitlist moves up."""
    for ev in Event.objects.filter(rsvps__user=user, end__gt=now()).exclude(created_by=user):
        cancel_rsvp(user, ev)


# ---------------------------------------------------------------- filters

WHEN_CHOICES = ("today", "this_week", "weekend", "next_week")
MINE_CHOICES = ("going", "waitlist", "hosting", "past")  # past = went to or hosted, last 30 days
PRICE_CHOICES = ("free", "paid")


def _parse_date(value) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except (TypeError, ValueError):
        return None


@dataclass
class EventFilters:
    when: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    interests: list[str] = field(default_factory=list)
    for_me: bool = False
    price: str | None = None
    q: str = ""
    host_club_id: str | None = None
    mine: str | None = None
    has_spots: bool = False
    past: bool = False  # events that ended in the last 30 days instead of upcoming ones

    @property
    def active(self) -> bool:
        """Whether any narrowing filter is set. `past` switches the list, so it doesn't count."""
        return any((self.when, self.date_from, self.date_to, self.interests, self.for_me, self.price,
                    self.q, self.host_club_id, self.mine, self.has_spots))

    @classmethod
    def from_querydict(cls, qd) -> "EventFilters":
        """Read ?when=&from=&to=&interest=…&for_me=1&price=&q=&host=&mine=&spots=1&past=1. Bad values are ignored."""
        def pick(key, allowed):
            v = qd.get(key)
            return v if v in allowed else None

        getlist = qd.getlist if hasattr(qd, "getlist") else (lambda k: qd.get(k) or [])
        return cls(
            when=pick("when", WHEN_CHOICES),
            date_from=_parse_date(qd.get("from")),
            date_to=_parse_date(qd.get("to")),
            interests=clean_tags(getlist("interest")),
            for_me=qd.get("for_me") in ("1", "true", True),
            price=pick("price", PRICE_CHOICES),
            q=(qd.get("q") or "").strip()[:80],
            host_club_id=(qd.get("host") or "").strip() or None,
            mine=pick("mine", MINE_CHOICES),
            has_spots=qd.get("spots") in ("1", "true", True),
            past=qd.get("past") in ("1", "true", True),
        )

    def as_dict(self) -> dict:
        """Session/JSON-safe copy (dates as ISO strings); from_querydict(as_dict()) round-trips."""
        return {
            "when": self.when, "from": self.date_from.isoformat() if self.date_from else None,
            "to": self.date_to.isoformat() if self.date_to else None, "interest": list(self.interests),
            "for_me": self.for_me, "price": self.price, "q": self.q, "host": self.host_club_id,
            "mine": self.mine, "spots": self.has_spots, "past": self.past,
        }


def _when_window(when: str) -> tuple[datetime, datetime]:
    t = today()
    week_start, week_end = week_bounds(t)
    if when == "today":
        return start_of_day(t), start_of_day(t + timedelta(days=1))
    if when == "this_week":
        return start_of_day(t), start_of_day(week_end + timedelta(days=1))
    if when == "weekend":  # Friday 5pm through Sunday night
        return start_of_day(week_start + timedelta(days=4)) + timedelta(hours=17), start_of_day(week_end + timedelta(days=1))
    nxt = week_start + timedelta(days=7)  # next_week
    return start_of_day(nxt), start_of_day(nxt + timedelta(days=7))


def filter_events(me: User, f: EventFilters) -> list[Event]:
    """Upcoming events `me` can see that match every active filter, soonest first. With `f.past`
    (or mine="past"), events that ended in the last 30 days instead, the most recent first.
    Time filters match any event that overlaps the window."""
    qs = past_events(me) if f.past or f.mine == "past" else visible_events(me)
    if f.when:
        a, b = _when_window(f.when)
        qs = qs.filter(start__lt=b, end__gt=a)
    if f.date_from:
        qs = qs.filter(end__gt=start_of_day(f.date_from))
    if f.date_to:
        qs = qs.filter(start__lt=start_of_day(f.date_to + timedelta(days=1)))
    if f.price == "free":
        qs = qs.filter(price=0)
    elif f.price == "paid":
        qs = qs.filter(price__gt=0)
    if f.q:
        qs = qs.filter(Q(title__icontains=f.q) | Q(description__icontains=f.q) | Q(location__icontains=f.q))
    if f.host_club_id:
        qs = qs.filter(host_club_id=f.host_club_id)
    if f.mine == "going":
        qs = qs.filter(pk__in=RSVP.objects.filter(user=me).values("event_id"))
    elif f.mine == "waitlist":
        qs = qs.filter(pk__in=WaitlistEntry.objects.filter(user=me).values("event_id"))
    elif f.mine == "hosting":
        qs = qs.filter(Q(created_by=me) | Q(host_club_id__in=_managed_club_ids(me)))
    elif f.mine == "past":
        going = RSVP.objects.filter(user=me).values("event_id")
        qs = qs.filter(Q(pk__in=going) | Q(created_by=me) | Q(host_club_id__in=_managed_club_ids(me)))
    if f.has_spots:
        qs = qs.filter(Q(capacity__isnull=True) | Q(capacity__gt=F("going_count")))
    events = list(qs)
    # Tags live in a JSON list (SQLite has no JSON-contains lookup), so match them in Python.
    if f.interests:
        wanted = set(f.interests)
        events = [e for e in events if wanted & set(e.interest_tags)]
    if f.for_me:
        mine = set(me.interests or [])
        events = [e for e in events if mine & set(e.interest_tags)]
    return events
