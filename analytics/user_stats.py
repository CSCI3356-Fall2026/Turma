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

from django.db.models import Count, Min

from accounts.models import User
from accounts.services import blocked_ids
from clubs.models import Club
from core.clock import now
from core.fmt import et
from core.interests import THEME_OF
from events.hosting import directory
from events.models import RSVP, Event, WaitlistEntry

from .event_stats import EventTotals, TopEvent, counted_guests, event_rows, top_events, window
from .periods import Change, Period, Selection, change
from .stats import Breakdown, Trend, TrendBuckets, breakdown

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


@dataclass
class Hosting(EventTotals):
    personal: Change | None = None  # events you posted as yourself
    for_clubs: Change | None = None  # events you posted under a club
    upcoming_events: int = 0
    upcoming_rsvps: int = 0
    events_trend: Trend | None = None  # events per bucket, stacked: personal, then club
    trend: Trend | None = None  # RSVPs per bucket, by event start
    top: list[TopEvent] = field(default_factory=list)


@dataclass
class UserDashboard:
    selection: Selection
    attending: Attending
    hosting: Hosting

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

def _went_to(me: User, period: Period | None) -> list[tuple[datetime, str, list[str]]]:
    """(start, host club id or "", tags) for each started event in the period you RSVP'd to."""
    if period is None:
        return []
    a, b = window(period)
    rows = (RSVP.objects.filter(user=me, event__start__gte=a, event__start__lt=b)
            .values_list("event__start", "event__host_club_id", "event__interest_tags"))
    return [(start, club or PERSONAL, tags or []) for start, club, tags in rows]


def _tag_counts(rows) -> Counter:
    return Counter(tag for _, _, tags in rows for tag in set(tags))


def _theme_counts(rows) -> Counter:
    return Counter(theme for _, _, tags in rows for theme in {THEME_OF[t] for t in tags if t in THEME_OF})


def attending(me: User, sel: Selection, tb: TrendBuckets) -> Attending:
    cur, prev = _went_to(me, sel.period), _went_to(me, sel.compare)
    compared = sel.compare is not None

    def clubs_of(rows):
        return Counter(club for _, club, _ in rows)

    by_club_cur, by_club_prev = clubs_of(cur), clubs_of(prev) if compared else None
    ids = {k for k in by_club_cur if k} | {k for k in (by_club_prev or {}) if k}
    names = dict(Club.objects.filter(pk__in=ids).values_list("pk", "name"))
    mine = directory().member_club_ids(me)
    interests = set(me.interests or [])
    n_prev = len(prev) if compared else None

    return Attending(
        events=change(len(cur), n_prev),
        clubs=change(len({k for k in by_club_cur if k}), len({k for k in by_club_prev if k}) if compared else None),
        upcoming=RSVP.objects.filter(user=me, event__start__gte=now()).count(),
        waitlisted=WaitlistEntry.objects.filter(user=me, event__end__gt=now()).count(),
        trend=tb.trend([r[0] for r in cur], [r[0] for r in prev]),
        by_club=breakdown(
            by_club_cur, by_club_prev, len(cur),
            label=lambda k: "Personal events" if k == PERSONAL else names.get(k, "A deleted club"),
            note=lambda k: "your club" if k in mine else "",
            highlight=lambda k: k in mine,
        ),
        by_tag=breakdown(_tag_counts(cur), _tag_counts(prev) if compared else None, len(cur), multi=True,
                         highlight=lambda t: t in interests, note=lambda t: "your interest" if t in interests else ""),
        by_theme=breakdown(_theme_counts(cur), _theme_counts(prev) if compared else None, len(cur), multi=True),
    )


# ---------------------------------------------------------------- hosting

def hosting(me: User, sel: Selection, tb: TrendBuckets) -> Hosting:
    hidden = blocked_ids(me)
    mine = Event.objects.filter(created_by=me)
    cur, prev = event_rows(mine, sel.period, hidden), event_rows(mine, sel.compare, hidden)
    upcoming = (mine.filter(start__gte=now())
                .aggregate(n=Count("pk", distinct=True),
                           going=Count("rsvps", filter=counted_guests("rsvps", hidden), distinct=True)))
    compared = sel.compare is not None
    base = EventTotals.compare(cur, prev if compared else None)

    def starts(rows, club: bool):
        return [e["start"] for e in rows if bool(e["host_club_id"]) == club]

    return Hosting(
        **vars(base),
        personal=change(len(starts(cur, False)), len(starts(prev, False)) if compared else None),
        for_clubs=change(len(starts(cur, True)), len(starts(prev, True)) if compared else None),
        events_trend=tb.stacked([("Personal", starts(cur, False)), ("For a club", starts(cur, True))],
                                [e["start"] for e in prev]),
        upcoming_events=upcoming["n"],
        upcoming_rsvps=upcoming["going"],
        trend=tb.weighted([(e["start"], e["going_n"]) for e in cur], [(e["start"], e["going_n"]) for e in prev]),
        top=top_events(cur),
    )


# ---------------------------------------------------------------- everything

def user_dashboard(me: User, sel: Selection) -> UserDashboard:
    tb = TrendBuckets.for_selection(sel)
    return UserDashboard(sel, attending(me, sel, tb), hosting(me, sel, tb))
