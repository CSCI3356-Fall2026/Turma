"""Events: visibility, filters, RSVP / waitlist / interested, creation, calendar, reminders, .ics
(spec §8.8–8.9, §11.4–11.5)."""

import calendar as pycal
import csv
import io
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q

from accounts.models import User
from accounts.services import ServiceError, blocked_ids, connected_ids, notify
from core.clock import ET, now
from core.constants import EVENT_TYPE_ART, PLACE_AREAS
from core.fmt import (
    days_between, et, month_day, price_text, short_date, start_of_day, time_text, today, week_bounds,
)

from .models import RSVP, Event, EventComment, WaitlistEntry


# ---------------------------------------------------------------- visibility

def can_see(me: User, ev: Event) -> bool:
    """Invite-only events are visible only to the host, invitees and (for club hosts) members."""
    if ev.visibility == "public":
        return True
    if ev.host_user_id == me.pk:
        return True
    if ev.invited_users.filter(pk=me.pk).exists():
        return True
    if ev.host_club_id and ev.host_club.memberships.filter(user=me).exists():
        return True
    return ev.invited_clubs.filter(memberships__user=me).exists()


def is_host(me: User, ev: Event) -> bool:
    if ev.host_user_id == me.pk:
        return True
    return bool(ev.host_club_id and ev.host_club.memberships.filter(user=me, role="officer").exists())


def visible_events(me: User, *, upcoming_only: bool = True) -> list[Event]:
    qs = Event.objects.select_related("host_club", "host_user").exclude(host_user__in=blocked_ids(me))
    qs = qs.filter(Q(host_club__isnull=True) | Q(host_club__status="approved") | Q(host_club__created_by=me))
    if upcoming_only:
        qs = qs.filter(end__gt=now())
    return [e for e in qs.order_by("start") if can_see(me, e)]


def upcoming_for_club(club, me: User | None = None) -> list[Event]:
    rows = Event.objects.filter(host_club=club, end__gt=now()).order_by("start")
    return [e for e in rows if me is None or can_see(me, e)]


# ---------------------------------------------------------------- filters

WHEN_CHOICES = ("tonight", "thisWeek", "weekend", "nextWeek")


def _in_when(ev: Event, when: str | None) -> bool:
    if not when:
        return True
    d = et(ev.start).date()
    t = today()
    week_start, week_end = week_bounds(t)
    if when == "tonight":
        return d == t and ev.end > now()
    if when == "thisWeek":
        return t <= d <= week_end
    if when == "weekend":
        sat = week_start + timedelta(days=5)
        fri = week_start + timedelta(days=4)
        return sat <= d <= week_end or (d == fri and et(ev.start).hour >= 17)
    if when == "nextWeek":
        nxt = week_start + timedelta(days=7)
        return nxt <= d <= nxt + timedelta(days=6)
    return True


@dataclass
class EventFilters:
    when: str | None = None
    free: bool = False
    paid: bool = False
    types: tuple[str, ...] = ()
    areas: tuple[str, ...] = ()  # "Mods" = place Mods; others = area
    q: str = ""

    @property
    def active(self) -> bool:
        return bool(self.when or self.free or self.paid or self.types or self.areas or self.q)


def apply_filters(events: list[Event], f: EventFilters) -> list[Event]:
    out = []
    for e in events:
        if not _in_when(e, f.when):
            continue
        if f.free != f.paid:  # one of them on
            if f.free and not e.is_free:
                continue
            if f.paid and e.is_free:
                continue
        if f.types and e.filter_type not in f.types:
            continue
        if f.areas and not any((a == "Mods" and e.place == "Mods") or (a != "Mods" and e.area == a) for a in f.areas):
            continue
        if f.q:
            hay = f"{e.title} {e.description} {e.place} {e.host_name} {e.type}".lower()
            if f.q.lower() not in hay:
                continue
        out.append(e)
    out.sort(key=lambda e: (e.start, -e.going_count))
    return out


def filter_events(me: User, f: EventFilters) -> list[Event]:
    return apply_filters(visible_events(me), f)


def tonight(me: User) -> list[Event]:
    """Events today starting after now (Home strip and greeting count)."""
    n = now()
    return [e for e in visible_events(me) if et(e.start).date() == today() and e.start > n]


def usual_area(me: User) -> str:
    areas = [r.event.area for r in me.rsvps.select_related("event")]
    return Counter(areas).most_common(1)[0][0] if areas else "Lower"


# ---------------------------------------------------------------- per-viewer info

def friends_going(me: User, ev: Event) -> list[User]:
    ids = connected_ids(me) - blocked_ids(me)
    return list(User.objects.filter(pk__in=ids, rsvps__event=ev).order_by("name"))


def is_going(me: User, ev: Event) -> bool:
    return ev.rsvps.filter(user=me).exists()


def is_waitlisted(me: User, ev: Event) -> bool:
    return ev.waitlist.filter(user=me).exists()


def is_interested(me: User, ev: Event) -> bool:
    return ev.interested.filter(pk=me.pk).exists()


def rsvp_state(me: User, ev: Event) -> str:
    """'host' | 'going' | 'waitlist' | 'full' | 'open'."""
    if ev.host_user_id == me.pk:
        return "host"
    if is_going(me, ev):
        return "going"
    if is_waitlisted(me, ev):
        return "waitlist"
    if ev.is_full:
        return "full"
    return "open"


def going_line(me: User, ev: Event) -> str:
    """'3 friends + 39 going' or '42 going'."""
    f = len(friends_going(me, ev))
    total = ev.going_count
    if not f:
        return f"{total} going"
    return f"{f} friend{'s' if f != 1 else ''} + {total - f} going"


def price_line(ev: Event) -> str:
    """'Free · BC ID required', '$5', '… · 12 spots left'."""
    base = price_text(float(ev.price))
    if ev.price_note:
        base += f" · {ev.price_note}"
    if ev.capacity is not None:
        base += f" · {ev.spots_left} spots left"
    return base


def price_pill(ev: Event) -> str:
    return price_text(float(ev.price))


# ---------------------------------------------------------------- actions

def rsvp(me: User, ev: Event) -> None:
    if not can_see(me, ev):
        raise ServiceError("This event isn’t available.")
    if is_going(me, ev):
        return
    if ev.host_user_id == me.pk:
        raise ServiceError("You’re hosting this event.")
    if ev.is_full:
        raise ServiceError("This event is full. Join the waitlist instead.")
    with transaction.atomic():
        RSVP.objects.create(event=ev, user=me)
        WaitlistEntry.objects.filter(event=ev, user=me).delete()
        _notify_hosts(me, ev)


def _notify_hosts(me: User, ev: Event) -> None:
    text = f"{me.name} is going to {ev.title}"
    href = f"/events/{ev.pk}"
    if ev.host_user_id:
        notify(ev.host_user, "rsvp_to_your_event", text, href=href, actor=me)
    elif ev.host_club_id:
        for m in ev.host_club.memberships.filter(role="officer").select_related("user"):
            notify(m.user, "rsvp_to_your_event", text, href=href, actor=me)


def cancel_rsvp(me: User, ev: Event) -> None:
    """Cancel; if there's a waitlist the first person is promoted and notified."""
    with transaction.atomic():
        deleted, _ = RSVP.objects.filter(event=ev, user=me).delete()
        if deleted:
            promote_waitlist(ev)


def promote_waitlist(ev: Event) -> None:
    while not ev.is_full:
        first = ev.waitlist.select_related("user").first()
        if not first:
            return
        RSVP.objects.get_or_create(event=ev, user=first.user)
        first.delete()
        notify(
            first.user, "event_reminder", f"A spot opened up. You’re going to {ev.title}",
            href=f"/events/{ev.pk}", meta="Waitlist",
        )


def join_waitlist(me: User, ev: Event) -> None:
    if not can_see(me, ev):
        raise ServiceError("This event isn’t available.")
    if not ev.is_full:
        rsvp(me, ev)
        return
    WaitlistEntry.objects.get_or_create(event=ev, user=me)


def leave_waitlist(me: User, ev: Event) -> None:
    WaitlistEntry.objects.filter(event=ev, user=me).delete()


def toggle_interested(me: User, ev: Event) -> bool:
    if is_interested(me, ev):
        ev.interested.remove(me)
        return False
    ev.interested.add(me)
    return True


def add_comment(me: User, ev: Event, text: str) -> EventComment:
    text = text.strip()
    if not text:
        raise ServiceError("Write a comment first.")
    return EventComment.objects.create(event=ev, author_user=me, text=text[:500])


def rsvp_list(ev: Event) -> list[RSVP]:
    return list(ev.rsvps.select_related("user").order_by("created_at"))


def rsvp_csv(ev: Event) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Name", "Class year", "RSVP time"])
    for r in rsvp_list(ev):
        w.writerow([r.user.name, r.user.class_year or "", et(r.created_at).strftime("%Y-%m-%d %H:%M")])
    return buf.getvalue()


# ---------------------------------------------------------------- create

@dataclass
class NewEvent:
    title: str
    type: str
    start: datetime | None
    end: datetime | None
    place: str
    description: str
    price: str = ""
    capacity: str = ""
    invite_only: bool = False
    host_club_id: str = ""
    invited_user_ids: tuple[str, ...] = ()
    invited_club_ids: tuple[str, ...] = ()
    flyer: object | None = None


def validate_event(data: NewEvent) -> dict[str, str]:
    errors: dict[str, str] = {}
    if not data.title.strip():
        errors["title"] = "Add a title."
    elif len(data.title) > 80:
        errors["title"] = "Keep the title under 80 characters."
    if data.start is None:
        errors["when"] = "Pick a date and time."
    elif data.start <= now():
        errors["when"] = "Pick a time in the future."
    if not data.place.strip():
        errors["where"] = "Pick a location."
    if not data.description.strip():
        errors["description"] = "Add a short description."
    elif len(data.description) > 500:
        errors["description"] = "Keep it under 500 characters."
    if data.price.strip():
        try:
            if Decimal(data.price.strip().lstrip("$")) < 0:
                raise InvalidOperation
        except InvalidOperation:
            errors["price"] = "Enter a price like 5 or leave it blank for Free."
    if data.capacity.strip() and (not data.capacity.strip().isdigit() or int(data.capacity) < 1):
        errors["capacity"] = "Enter a whole number, or leave it blank for no limit."
    return errors


def create_event(me: User, data: NewEvent) -> Event:
    from clubs.models import Club
    from clubs.services import is_officer

    errors = validate_event(data)
    if errors:
        raise ServiceError(next(iter(errors.values())))
    club = None
    if data.host_club_id:
        club = Club.objects.filter(pk=data.host_club_id).first()
        if not club or not is_officer(me, club):
            raise ServiceError("You can only post events for clubs you run.")
    gradient, icon = EVENT_TYPE_ART.get(data.type, ("g1", "spark"))
    assert data.start is not None
    end = data.end if data.end and data.end > data.start else data.start + timedelta(hours=2)
    price = Decimal(data.price.strip().lstrip("$")) if data.price.strip() else Decimal(0)
    with transaction.atomic():
        ev = Event.objects.create(
            title=data.title.strip(), type=data.type, start=data.start, end=end, place=data.place.strip(),
            area=PLACE_AREAS.get(data.place.strip(), "Middle"), price=price,
            capacity=int(data.capacity) if data.capacity.strip() else None,
            description=data.description.strip(), gradient=gradient, icon=icon,
            visibility="invite" if data.invite_only else "public",
            host_club=club, host_user=None if club else me,
        )
        if data.flyer is not None:
            ev.flyer = data.flyer
            ev.save(update_fields=["flyer"])
        if data.invited_user_ids:
            ev.invited_users.set(User.objects.filter(pk__in=data.invited_user_ids))
        if data.invited_club_ids:
            ev.invited_clubs.set(Club.objects.filter(pk__in=data.invited_club_ids))
        if club:
            for m in club.memberships.select_related("user"):
                notify(m.user, "club_update", f"{club.short_name} posted {ev.title}", href=f"/events/{ev.pk}", club=club, actor=me)
    return ev


def parse_when_choice(choice: str, custom_start: str = "", custom_end: str = "") -> tuple[datetime | None, datetime | None]:
    """Create-event 'When' select: tonight-next-hour | tomorrow-7pm | saturday-9am | custom."""
    n = et(now())
    if choice == "tonight":
        start = (n + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
        return start, start + timedelta(hours=2)
    if choice == "tomorrow":
        d = n.date() + timedelta(days=1)
        start = datetime(d.year, d.month, d.day, 19, tzinfo=ET)
        return start, start + timedelta(hours=2)
    if choice == "saturday":
        days = (5 - n.weekday()) % 7 or 7
        d = n.date() + timedelta(days=days)
        start = datetime(d.year, d.month, d.day, 9, tzinfo=ET)
        return start, start + timedelta(hours=2)
    if choice == "custom" and custom_start:
        try:
            start = datetime.fromisoformat(custom_start).replace(tzinfo=ET)
        except ValueError:
            return None, None
        end = None
        if custom_end:
            try:
                if "T" in custom_end:
                    end = datetime.fromisoformat(custom_end).replace(tzinfo=ET)
                else:
                    hh, mm = (int(x) for x in custom_end.split(":")[:2])
                    end = start.replace(hour=hh, minute=mm)
                    if end <= start:
                        end += timedelta(days=1)
            except ValueError:
                end = None
        return start, end or start + timedelta(hours=2)
    return None, None


def tonight_label() -> str:
    """'Tonight 9pm (suggested)' — the next whole hour."""
    start = (et(now()) + timedelta(hours=1)).replace(minute=0)
    return f"Tonight {time_text(start)} (suggested)"


# ---------------------------------------------------------------- calendar

@dataclass
class AgendaItem:
    event: Event
    badge: str  # Going | Interested | Club
    group: str  # This week | Next week | Later

    @property
    def badge_class(self) -> str:
        return {"Going": "ok", "Club": "gold"}.get(self.badge, "")


def agenda(me: User, kind: str = "all") -> list[AgendaItem]:
    """Going (incl. hosting) > Interested > Club (upcoming events of my clubs). Today onward."""
    t = today()
    _, week_end = week_bounds(t)
    next_end = week_end + timedelta(days=7)
    start_today = start_of_day(t)
    my_club_ids = set(me.memberships.values_list("club_id", flat=True))
    items: list[AgendaItem] = []
    for e in visible_events(me, upcoming_only=False):
        if e.start < start_today:
            continue
        if is_going(me, e) or e.host_user_id == me.pk:
            badge = "Going"
        elif is_interested(me, e):
            badge = "Interested"
        elif e.host_club_id in my_club_ids:
            badge = "Club"
        else:
            continue
        if kind == "events" and badge == "Club":
            continue
        if kind == "club" and badge != "Club":
            continue
        d = et(e.start).date()
        group = "This week" if d <= week_end else ("Next week" if d <= next_end else "Later")
        items.append(AgendaItem(e, badge, group))
    return items


def group_agenda(items: list[AgendaItem]) -> list[tuple[str, list[AgendaItem]]]:
    out: list[tuple[str, list[AgendaItem]]] = []
    for name in ("This week", "Next week", "Later"):
        rows = [i for i in items if i.group == name]
        if rows:
            out.append((name, rows))
    return out


@dataclass
class CalCell:
    day: int
    date: date
    mute: bool
    ev: bool
    on: bool


def month_grid(year: int, month: int, event_days: set[date], selected: date | None = None) -> list[CalCell]:
    """Monday-first month grid with leading/trailing days muted; .on = today (or selected) when in view."""
    cal = pycal.Calendar(firstweekday=0)
    t = today()
    mark = selected or t
    cells = []
    for d in cal.itermonthdates(year, month):
        cells.append(CalCell(d.day, d, d.month != month, d in event_days, d == mark and d.month == month))
    return cells


def month_nav(year: int, month: int) -> dict[str, str]:
    py, pm = (year - 1, 12) if month == 1 else (year, month - 1)
    ny, nm = (year + 1, 1) if month == 12 else (year, month + 1)
    return {"prev": f"{py}-{pm:02d}", "next": f"{ny}-{nm:02d}"}


def event_days(events: list[Event]) -> set[date]:
    return {et(e.start).date() for e in events}


# ---------------------------------------------------------------- reminders

def run_reminders(me: User) -> None:
    """Event reminders fire 2 hours before for going users with Event reminders on."""
    n = now()
    for r in me.rsvps.select_related("event").filter(event__start__gt=n, event__start__lte=n + timedelta(hours=2)):
        ev = r.event
        if ev.reminded.filter(pk=me.pk).exists():
            continue
        ev.reminded.add(me)
        short = ev.title.split(" at ")[0]
        notify(me, "event_reminder", f"{short} starts at {time_text(ev.start)}", href=f"/events/{ev.pk}")


# ---------------------------------------------------------------- .ics

def _ics_dt(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _ics_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def ics_for(events: list[Event]) -> str:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Turma//BC//EN", "CALSCALE:GREGORIAN"]
    stamp = _ics_dt(now())
    for e in events:
        lines += [
            "BEGIN:VEVENT",
            f"UID:{e.pk}@turma.bc",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_ics_dt(e.start)}",
            f"DTEND:{_ics_dt(e.end)}",
            f"SUMMARY:{_ics_escape(e.title)}",
            f"LOCATION:{_ics_escape(e.place)}",
            f"DESCRIPTION:{_ics_escape(e.description)}",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# ---------------------------------------------------------------- misc text

def agenda_meta(item: AgendaItem, with_host: bool = False) -> str:
    e = item.event
    if not with_host:
        return f"{time_text(e.start)} · {e.place}"
    if item.badge == "Club":
        return f"{e.place} · {e.host_name}"
    return f"{time_text(e.start)} · {e.place} · hosted by {e.host_name}"


def detail_when(e: Event) -> str:
    from core.fmt import long_date

    return long_date(e.start, e.end)


def selected_day_label(d: date) -> str:
    return month_day(d)


def is_within_days(e: Event, n: int) -> bool:
    return 0 <= days_between(now(), e.start) < n


def short_date_text(e: Event) -> str:
    return short_date(e.start)


# ---------------------------------------------------------------- page helpers (Events pages)

def where_text(e: Event) -> str:
    """'The Rat, Lower'"""
    return f"{e.place}, {e.area}" if e.area else e.place


def friends_count_line(n_friends: int, total: int, *, are: bool = True) -> str:
    """Detail: '3 friends are going' / '1 friend is going'; overview card: '3 friends going'.
    No friends → '{total} going'."""
    if not n_friends:
        return f"{total} going"
    noun = "friend" if n_friends == 1 else "friends"
    if not are:
        return f"{n_friends} {noun} going"
    return f"{n_friends} {noun} {'is' if n_friends == 1 else 'are'} going"


def flyer_meta(e: Event) -> str:
    """Desktop overview flyer line: '{host} · {n} going', '{place} · …' for long club names,
    '… · {n} spots' when capacity is set."""
    who = e.place if (e.host_club_id and len(e.host_name) > 16) else e.host_name
    tail = f"{e.spots_left} spots" if e.capacity is not None else f"{e.going_count} going"
    return f"{who} · {tail}"


def alert_payload(f: EventFilters) -> dict:
    return {
        "when": f.when or "", "free": f.free, "paid": f.paid,
        "types": sorted(f.types), "areas": sorted(f.areas),
    }


def filters_from_payload(d: dict) -> EventFilters:
    return EventFilters(
        when=d.get("when") or None, free=bool(d.get("free")), paid=bool(d.get("paid")),
        types=tuple(d.get("types") or ()), areas=tuple(d.get("areas") or ()),
    )


def has_event_alert(me: User, f: EventFilters) -> bool:
    from .models import EventAlert

    payload = alert_payload(f)
    return any(a.filters == payload for a in EventAlert.objects.filter(user=me))


def set_event_alert(me: User, f: EventFilters, on: bool) -> None:
    """'Alert me to new matches': on saves the filter set, off removes it."""
    from .models import EventAlert

    payload = alert_payload(f)
    mine = [a for a in EventAlert.objects.filter(user=me) if a.filters == payload]
    if on and not mine:
        EventAlert.objects.create(user=me, filters=payload)
    elif not on:
        EventAlert.objects.filter(pk__in=[a.pk for a in mine]).delete()


def notify_event_alerts(ev: Event, actor: User) -> int:
    """A new event notifies everyone whose saved alert it matches (and who can see it)."""
    from .models import EventAlert

    sent: set[str] = set()
    for a in EventAlert.objects.select_related("user").exclude(user=actor):
        if a.user_id in sent or not can_see(a.user, ev):
            continue
        if apply_filters([ev], filters_from_payload(a.filters)):
            notify(a.user, "event_reminder", f"New event matches your alert: {ev.title}",
                   href=f"/events/{ev.pk}", actor=actor, meta="Event alert")
            sent.add(a.user_id)
    return len(sent)
