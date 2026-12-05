"""Numbers for your own dashboard (/dashboard): the events you went to and the events you hosted,
over a chosen period and the comparison period (see analytics/periods.py).

Definitions, which the page repeats in plain words:
  * "Went to" = you RSVP'd and the event has started. RSVPs are the only attendance signal (there is
    no check-in). Events that haven't started are counted separately as upcoming.
  * An event belongs to the period its start falls in, in Boston time.
  * "Hosted" = every event you posted, split into personal ones and ones posted under a club. If a
    host's account is deleted, its club events pass to the club's president, history and all.
  * Guest counts leave out staff and demo accounts and anyone you or they blocked (the same
    people the app already hides from you).
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import NamedTuple

from django.db.models import Count, Min

from accounts.models import User
from accounts.services import blocked_ids, connected_ids
from clubs.models import Club, MembershipSpell
from core.clock import now
from core.fmt import et
from core.interests import THEME_OF
from events.hosting import directory
from events.models import RSVP, Event, WaitlistEntry
from events.services import visible_events

from .club_stats import PUBLIC, YEAR_ORDER, private_breakdown, year_label
from .event_stats import EventTotals, TopEvent, counted_guests, event_rows, top_events, window
from .filters import PERSONAL as FILTER_PERSONAL
from .insights import Grid, Streak, lead_times, share_change, week_grid, week_streaks
from .periods import Change, Period, Selection, change
from .stats import Breakdown, Row, Trend, TrendBuckets, breakdown, change_of, ratio

PERSONAL = ""  # the by-club key for events not posted under a club


@dataclass
class Attending:
    events: Change
    clubs: Change  # distinct clubs whose events you went to
    upcoming: int  # RSVPs to events that haven't started
    waitlisted: int  # waitlist spots for events that haven't ended
    trend: Trend
    by_club: Breakdown
    by_tag: Breakdown
    by_theme: Breakdown
    busiest: Grid | None = None  # when the events you went to happened (weekday × time of day)
    streak: Streak | None = None  # weeks in a row with at least one event, all time
    matched: Change | None = None  # events sharing a tag with your profile interests
    discovered: Change | None = None  # ...and events outside them
    new_tags: Breakdown | None = None  # tags you tried that aren't on your profile
    with_friends: Change | None = None  # events at least one of your connections also went to
    paid: Change | None = None  # events with a price
    spent: Change | None = None  # what those prices add up to (dollars)
    clubs_joined: Change | None = None
    clubs_left: Change | None = None


@dataclass
class Hosting(EventTotals):
    personal: Change | None = None  # events you posted as yourself
    for_clubs: Change | None = None  # events you posted under a club
    upcoming_events: int = 0
    upcoming_rsvps: int = 0
    events_trend: Trend | None = None  # events per bucket, stacked: personal, then club
    trend: Trend | None = None  # RSVPs per bucket, by event start
    top: list[TopEvent] = field(default_factory=list)
    lead: Breakdown | None = None  # how long before your events people RSVP'd
    returning: Change | None = None  # guests who'd been to one of your earlier events
    first_time: Change | None = None  # guests new to your events
    best_time: Grid | None = None  # average RSVPs by weekday × time of day
    from_network: Change | None = None  # % of RSVPs from your connections
    from_connections: Change | None = None  # RSVPs from people you're connected with
    from_others: Change | None = None  # ...and from everyone else
    trend_by_network: Trend | None = None  # RSVPs per bucket, stacked: connections, then others
    by_visibility: Breakdown | None = None  # average RSVPs per event, by who could see it
    guest_years: Breakdown | None = None  # class years of the different people who came


@dataclass
class ClubEngagement:
    """Your engagement with one club in the period (the club filter): what it held that you could
    see, what you went to and what you posted for it."""
    name: str
    held: Change  # the club's events that started in the period, as you can see them
    went: Change  # ...that you RSVP'd to
    posted: Change  # ...that you posted
    rate: Change | None  # % of the ones you didn't post that you went to (None: nothing to go to)


@dataclass
class EventFocus:
    """One of your events, picked with the event filter: who RSVP'd, in aggregate."""
    id: str
    title: str
    start: datetime
    going: int
    capacity: int | None
    waiting: int
    class_year: Breakdown | None  # None: fewer than 3 guests
    interests: Breakdown | None  # of guests who show interests to everyone
    interests_shared: int


@dataclass(frozen=True)
class UserFilter:
    club: str = ""  # a club id, filters.PERSONAL, or "" for all
    tag: str = ""  # an interest label
    event: str = ""  # one of your events (Hosting only)

    def club_ok(self, host_club_id: str | None) -> bool:
        if not self.club:
            return True
        return not host_club_id if self.club == FILTER_PERSONAL else host_club_id == self.club

    def tag_ok(self, tags) -> bool:
        return not self.tag or self.tag in (tags or [])


@dataclass
class UserDashboard:
    selection: Selection
    attending: Attending
    hosting: Hosting
    engagement: ClubEngagement | None = None
    focus: EventFocus | None = None

    @property
    def has_activity(self) -> bool:
        """Anything at all to show, in either period or coming up."""
        a, h = self.attending, self.hosting
        return bool(a.events.value or a.events.prev or a.upcoming or a.waitlisted
                    or h.events.value or h.events.prev or h.upcoming_events)


# ---------------------------------------------------------------- helpers

def earliest_day(me: User) -> date:
    """Where "All time" starts: when you joined, or your first hosted event if earlier (club events
    can be handed to you from someone else)."""
    first_hosted = Event.objects.filter(created_by=me).aggregate(first=Min("start"))["first"]
    return et(min(filter(None, [me.created_at, first_hosted]))).date()


# ---------------------------------------------------------------- attending

class Went(NamedTuple):
    start: datetime
    club: str  # host club id, or PERSONAL
    tags: list[str]
    id: str
    price: Decimal


def _went_to(me: User, period: Period | None, f: "UserFilter" = None) -> list[Went]:
    """Each started event in the period you RSVP'd to (club and tag filters applied)."""
    if period is None:
        return []
    f = f or UserFilter()
    a, b = window(period)
    rows = (RSVP.objects.filter(user=me, event__start__gte=a, event__start__lt=b)
            .values_list("event__start", "event__host_club_id", "event__interest_tags", "event_id", "event__price"))
    return [Went(start, club or PERSONAL, tags or [], eid, price) for start, club, tags, eid, price in rows
            if f.club_ok(club) and f.tag_ok(tags)]


def _upcoming(qs, f: "UserFilter") -> int:
    """How many of an RSVP / waitlist queryset's events pass the club and tag filters."""
    return sum(1 for club, tags in qs.values_list("event__host_club_id", "event__interest_tags")
               if f.club_ok(club) and f.tag_ok(tags))


def _tag_counts(rows) -> Counter:
    return Counter(tag for r in rows for tag in set(r.tags))


def _theme_counts(rows) -> Counter:
    return Counter(theme for r in rows for theme in {THEME_OF[t] for t in r.tags if t in THEME_OF})


def _all_time_starts(me: User, f: UserFilter) -> list[datetime]:
    """Every started event you RSVP'd to (for streaks), with the club and tag filters."""
    rows = (RSVP.objects.filter(user=me, event__start__lt=now())
            .values_list("event__start", "event__host_club_id", "event__interest_tags"))
    return [start for start, club, tags in rows if f.club_ok(club) and f.tag_ok(tags)]


def _with_friends(me: User, rows: list[Went], friends: set[str]) -> int:
    """How many of these events at least one of your connections also RSVP'd to."""
    if not rows or not friends:
        return 0
    return (RSVP.objects.filter(event_id__in=[r.id for r in rows], user_id__in=friends)
            .values("event_id").distinct().count())


def _club_moves(me: User, period: Period | None) -> tuple[int, int] | None:
    """(clubs joined, clubs left) in the period, from your membership history."""
    if period is None:
        return None
    a, b = window(period)
    spells = MembershipSpell.objects.filter(user=me)
    return (spells.filter(joined_at__gte=a, joined_at__lt=b).count(),
            spells.filter(left_at__gte=a, left_at__lt=b).count())


def attending(me: User, sel: Selection, tb: TrendBuckets, f: UserFilter = UserFilter()) -> Attending:
    cur, prev = _went_to(me, sel.period, f), _went_to(me, sel.compare, f)
    compared = sel.compare is not None

    def clubs_of(rows):
        return Counter(r.club for r in rows)

    by_club_cur, by_club_prev = clubs_of(cur), clubs_of(prev) if compared else None
    ids = {k for k in by_club_cur if k} | {k for k in (by_club_prev or {}) if k}
    names = dict(Club.objects.filter(pk__in=ids).values_list("pk", "name"))
    mine = directory().member_club_ids(me)
    interests = set(me.interests or [])
    n_prev = len(prev) if compared else None
    friends = connected_ids(me) - blocked_ids(me)
    moves, moves_p = _club_moves(me, sel.period), _club_moves(me, sel.compare)

    def fits(rows):
        return [r for r in rows if interests & set(r.tags)]

    return Attending(
        events=change(len(cur), n_prev),
        clubs=change(len({k for k in by_club_cur if k}), len({k for k in by_club_prev if k}) if compared else None),
        upcoming=_upcoming(RSVP.objects.filter(user=me, event__start__gte=now()), f),
        waitlisted=_upcoming(WaitlistEntry.objects.filter(user=me, event__end__gt=now()), f),
        trend=tb.trend([r.start for r in cur], [r.start for r in prev]),
        by_club=breakdown(
            by_club_cur, by_club_prev, len(cur),
            label=lambda k: "Personal events" if k == PERSONAL else names.get(k, "A deleted club"),
            note=lambda k: "your club" if k in mine else "",
            highlight=lambda k: k in mine,
        ),
        by_tag=breakdown(_tag_counts(cur), _tag_counts(prev) if compared else None, len(cur), multi=True,
                         highlight=lambda t: t in interests, note=lambda t: "your interest" if t in interests else ""),
        by_theme=breakdown(_theme_counts(cur), _theme_counts(prev) if compared else None, len(cur), multi=True),
        busiest=week_grid((r.start, 1) for r in cur),
        streak=week_streaks(_all_time_starts(me, f), et(now()).date()),
        matched=change(len(fits(cur)), len(fits(prev)) if compared else None),
        discovered=change(len(cur) - len(fits(cur)), len(prev) - len(fits(prev)) if compared else None),
        new_tags=breakdown(Counter(t for r in cur for t in set(r.tags) if t not in interests),
                           Counter(t for r in prev for t in set(r.tags) if t not in interests) if compared else None,
                           len(cur), multi=True),
        with_friends=change(_with_friends(me, cur, friends), _with_friends(me, prev, friends) if compared else None),
        paid=change(sum(1 for r in cur if r.price), sum(1 for r in prev if r.price) if compared else None),
        spent=change(float(sum(r.price for r in cur)), float(sum(r.price for r in prev)) if compared else None),
        clubs_joined=change(moves[0], moves_p[0] if moves_p else None),
        clubs_left=change(moves[1], moves_p[1] if moves_p else None),
    )


# ---------------------------------------------------------------- hosting

def _hosted_rows(me: User, period: Period | None, hidden: set[str], f: UserFilter) -> list[dict]:
    rows = event_rows(Event.objects.filter(created_by=me), period, hidden)
    return [e for e in rows if f.club_ok(e["host_club_id"]) and f.tag_ok(e["interest_tags"])
            and (not f.event or e["id"] == f.event)]


def hosted_options(me: User, sel: Selection, f: UserFilter = UserFilter()) -> list[dict]:
    """Your events that started in the period (newest first), for the event filter."""
    rows = _hosted_rows(me, sel.period, set(), UserFilter(f.club, f.tag))
    return sorted(rows, key=lambda e: e["start"], reverse=True)


def _guests(event_ids, hidden: set[str]) -> list[tuple[str, datetime, datetime]]:
    """(guest id, RSVP time, event start) for the counted guests of these events."""
    return list(RSVP.objects.filter(event_id__in=list(event_ids), user__is_staff=False, user__is_demo=False)
                .exclude(user_id__in=hidden).values_list("user_id", "created_at", "event__start"))


def _returning(me: User, period: Period | None, guests: list, hidden: set[str]) -> tuple[int, int]:
    """(returning, first-time) guests: had they RSVP'd to one of your events before the period?"""
    if period is None:
        return 0, 0
    ids = {g for g, _, _ in guests}
    before = set(RSVP.objects.filter(event__created_by=me, event__start__lt=period.start, user_id__in=ids)
                 .exclude(user_id__in=hidden).values_list("user_id", flat=True))
    return len(ids & before), len(ids - before)


VISIBILITY_LABELS = {"public": "Anyone", "connections": "Connections only", "members": "Club members only"}


def _by_visibility(rows: list[dict]) -> Breakdown:
    """Average RSVPs per event for each visibility setting you used."""
    n, total = Counter(), Counter()
    for e in rows:
        n[e["visibility"]] += 1
        total[e["visibility"]] += e["going_n"]
    keys = [k for k in VISIBILITY_LABELS if n[k]]
    return Breakdown([Row(VISIBILITY_LABELS[k], total[k] / n[k], note=f"{n[k]} event{'s' * (n[k] != 1)}")
                      for k in keys], sum(n.values()))


def _guest_years(ids: set[str]) -> Breakdown | None:
    """Class years of the different people who came (no group under 3, as on club insights)."""
    years = Counter(y or "" for y in User.objects.filter(pk__in=ids).values_list("class_year", flat=True))
    return private_breakdown(years, None, sum(years.values()), label=year_label, order=YEAR_ORDER)


def hosting(me: User, sel: Selection, tb: TrendBuckets, f: UserFilter = UserFilter()) -> Hosting:
    hidden = blocked_ids(me)
    compared = sel.compare is not None and not f.event  # one event has no "before"
    cur = _hosted_rows(me, sel.period, hidden, f)
    prev = _hosted_rows(me, sel.compare, hidden, f) if compared else []
    coming = (Event.objects.filter(created_by=me, start__gte=now())
              .annotate(going_n=Count("rsvps", filter=counted_guests("rsvps", hidden), distinct=True))
              .values("host_club_id", "interest_tags", "going_n"))
    coming = [e for e in coming if f.club_ok(e["host_club_id"]) and f.tag_ok(e["interest_tags"])] if not f.event else []
    upcoming = {"n": len(coming), "going": sum(e["going_n"] for e in coming)}
    base = EventTotals.compare(cur, prev if compared else None)

    def starts(rows, club: bool):
        return [e["start"] for e in rows if bool(e["host_club_id"]) == club]

    cur_guests = _guests((e["id"] for e in cur), hidden)
    prev_guests = _guests((e["id"] for e in prev), hidden) if compared else []
    friends = connected_ids(me) - hidden

    def network(guests):
        return sum(1 for g, _, _ in guests if g in friends), len(guests)

    net, net_p = network(cur_guests), network(prev_guests) if compared else (None, None)
    ret, new = _returning(me, sel.period, cur_guests, hidden)
    ret_p, new_p = _returning(me, sel.compare, prev_guests, hidden) if compared else (None, None)
    return Hosting(
        **vars(base),
        lead=lead_times([(r, s) for _, r, s in cur_guests], [(r, s) for _, r, s in prev_guests] if compared else None),
        returning=change(ret, ret_p),
        first_time=change(new, new_p),
        best_time=week_grid(((e["start"], e["going_n"]) for e in cur), kind="avg"),
        from_network=share_change(net[0], net[1], net_p[0], net_p[1]),
        from_connections=change(net[0], net_p[0]),
        from_others=change(net[1] - net[0], net_p[1] - net_p[0] if compared else None),
        trend_by_network=tb.stacked(
            [("From your connections", [s for g, _, s in cur_guests if g in friends]),
             ("From others", [s for g, _, s in cur_guests if g not in friends])],
            [s for _, _, s in prev_guests] if compared else None),
        by_visibility=_by_visibility(cur),
        guest_years=_guest_years({g for g, _, _ in cur_guests}),
        personal=change(len(starts(cur, False)), len(starts(prev, False)) if compared else None),
        for_clubs=change(len(starts(cur, True)), len(starts(prev, True)) if compared else None),
        events_trend=tb.stacked([("Personal", starts(cur, False)), ("For a club", starts(cur, True))],
                                [e["start"] for e in prev] if compared else None),
        upcoming_events=upcoming["n"],
        upcoming_rsvps=upcoming["going"],
        trend=tb.weighted([(e["start"], e["going_n"]) for e in cur],
                          [(e["start"], e["going_n"]) for e in prev] if compared else None),
        top=top_events(cur),
    )


# ---------------------------------------------------------------- one club, one event

def club_options(me: User) -> list[tuple[str, str]]:
    """Clubs to filter by: ones you're in, went to events of, or posted for (A–Z)."""
    ids = (set(directory().member_club_ids(me))
           | set(RSVP.objects.filter(user=me).exclude(event__host_club_id=None).values_list("event__host_club_id", flat=True))
           | set(Event.objects.filter(created_by=me).exclude(host_club_id=None).values_list("host_club_id", flat=True)))
    return sorted(Club.objects.filter(pk__in=ids).values_list("pk", "name"), key=lambda c: c[1].lower())


def engagement(me: User, sel: Selection, f: UserFilter, went: Change) -> ClubEngagement | None:
    if not f.club or f.club == FILTER_PERSONAL:
        return None
    name = Club.objects.filter(pk=f.club).values_list("name", flat=True).first() or "This club"
    compared = sel.compare is not None

    def counts(period):
        a, b = window(period)
        rows = (visible_events(me, upcoming_only=False).filter(host_club_id=f.club, start__gte=a, start__lt=b)
                .values_list("created_by_id", "interest_tags"))
        rows = [r for r in rows if f.tag_ok(r[1])]
        return len(rows), sum(1 for by, _ in rows if by == me.pk)

    held, posted = counts(sel.period)
    held_p, posted_p = counts(sel.compare) if compared else (None, None)

    def rate(w, h, p):
        return ratio(w * 100, h - p) if h is not None else None

    return ClubEngagement(
        name=name,
        held=change(held, held_p),
        went=went,
        posted=change(posted, posted_p),
        rate=change_of(rate(went.value, held, posted), rate(went.prev, held_p, posted_p) if compared else None),
    )


def event_focus(me: User, f: UserFilter, hosted: list[dict]) -> EventFocus | None:
    """The picked event's guests in aggregate: class year (everyone) and interests (public only),
    never a group under 3, the same rules as club insights."""
    e = next((e for e in hosted if e["id"] == f.event), None)
    if e is None:
        return None
    guests = (User.objects.filter(rsvps__event_id=e["id"], is_staff=False, is_demo=False)
              .exclude(pk__in=blocked_ids(me))
              .values("class_year", "interests", "privacy_bio_interests"))
    guests = list(guests)
    public = [g for g in guests if g["privacy_bio_interests"] in PUBLIC]
    return EventFocus(
        id=e["id"], title=e["title"], start=e["start"], going=e["going_n"], capacity=e["capacity"],
        waiting=e["waiting_n"],
        class_year=private_breakdown(Counter(g["class_year"] or "" for g in guests), None, len(guests),
                                     label=year_label, order=YEAR_ORDER),
        interests=private_breakdown(Counter(i for g in public for i in set(g["interests"] or [])), None,
                                    len(public), multi=True),
        interests_shared=len(public),
    )


# ---------------------------------------------------------------- everything

def user_dashboard(me: User, sel: Selection, f: UserFilter = UserFilter()) -> UserDashboard:
    tb = TrendBuckets.for_selection(sel)
    a = attending(me, sel, tb, UserFilter(f.club, f.tag))  # the event filter is for Hosting
    h = hosting(me, sel, tb, f)
    focus = event_focus(me, f, _hosted_rows(me, sel.period, blocked_ids(me), f)) if f.event else None
    return UserDashboard(sel, a, h, engagement(me, sel, f, a.events), focus)
