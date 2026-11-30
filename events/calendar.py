"""Calendar data: a month grid with per-day event counts, and one day's agenda split into "your
events" and "also happening". Built on events.services, so the same visibility rules apply
(public, connections and club-members events, blocks hidden). The page is in events/views.py.

"Your events" are the ones you're going to, waitlisted for, hosting, or can manage through a club.

Looking back is limited to the 30 days events are kept (services.PAST_WINDOW): earliest_day() is
the first day you can open, earlier days in the grid are `out_of_range`, ?date= before it is
moved up to it, and there's no "previous month" once that month is entirely out of range. Events
outside the window are never counted, even before the cleanup has deleted them.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from django.db.models import Q, QuerySet

from accounts.models import User
from core.clock import now
from core.fmt import MONTHS_LONG, et, start_of_day, today

from . import services as svc
from .models import RSVP, Event, WaitlistEntry

WEEKDAY_LABELS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]  # weeks start on Sunday
MAX_YEARS_AWAY = 5  # ?date= further than this from today falls back to today


def earliest_day() -> date:
    """The first day the calendar can show: today minus the 30 days events are kept."""
    return today() - svc.PAST_WINDOW


@dataclass
class CalendarDay:
    """One square of the month grid."""

    date: date
    in_month: bool  # False for the leading/trailing days from the months around it
    is_today: bool
    is_selected: bool
    mine_count: int = 0  # events on your calendar that start this day
    other_count: int = 0  # other events you can see that start this day
    out_of_range: bool = False  # before earliest_day(): nothing is kept that far back

    @property
    def iso(self) -> str:
        return self.date.isoformat()

    @property
    def is_past(self) -> bool:
        return self.date < today()


@dataclass
class Month:
    """A month grid: `weeks` of 7 CalendarDays (Sunday first), always whole weeks."""

    first: date  # the 1st of the month
    weeks: list[list[CalendarDay]] = field(default_factory=list)

    @property
    def title(self) -> str:
        return f"{MONTHS_LONG[self.first.month - 1]} {self.first.year}"

    @property
    def prev_first(self) -> date:
        return (self.first - timedelta(days=1)).replace(day=1)

    @property
    def next_first(self) -> date:
        return (self.first + timedelta(days=32)).replace(day=1)

    @property
    def has_prev(self) -> bool:
        """Whether any of the previous month is still within the 30-day lookback."""
        return self.first > earliest_day()

    @property
    def prev_day(self) -> date:
        """The day the "previous month" link opens: its 1st, or earliest_day() if that's later."""
        return max(self.prev_first, earliest_day())


def parse_day(value) -> date:
    """?date=YYYY-MM-DD, or today when it's missing, malformed or absurdly far ahead. A day before
    earliest_day() becomes earliest_day(), since nothing older is kept."""
    t = today()
    try:
        d = date.fromisoformat(value) if value else t
    except (TypeError, ValueError):
        return t
    if d.year - t.year > MAX_YEARS_AWAY:
        return t
    return max(d, earliest_day())


def mine_q(me: User) -> Q:
    """Events that belong on `me`'s calendar: going, waitlisted, hosting or managing."""
    going = RSVP.objects.filter(user=me).values("event_id")
    waiting = WaitlistEntry.objects.filter(user=me).values("event_id")
    return (Q(pk__in=going) | Q(pk__in=waiting) | Q(created_by=me)
            | Q(host_club_id__in=svc._managed_club_ids(me)))


def _between(me: User, a: datetime, b: datetime) -> QuerySet[Event]:
    """Events `me` can see that overlap [a, b), leaving out anything past the 30-day window."""
    return (svc.visible_events(me, upcoming_only=False)
            .filter(start__lt=b, end__gt=max(a, now() - svc.PAST_WINDOW))
            .order_by("start", "pk"))


def month_grid(me: User, month: date, selected: date | None = None) -> Month:
    """The month containing `month` as whole Sunday-to-Saturday weeks, each day counting the
    events that start on it (2 queries, however many events)."""
    first = month.replace(day=1)
    grid_start = first - timedelta(days=(first.weekday() + 1) % 7)  # back to Sunday
    next_first = (first + timedelta(days=32)).replace(day=1)
    days = (next_first - grid_start).days
    grid_end = grid_start + timedelta(days=days + (-days) % 7)  # forward to the next Sunday

    qs = _between(me, start_of_day(grid_start), start_of_day(grid_end))
    mine_ids = set(qs.filter(mine_q(me)).values_list("pk", flat=True))
    mine_counts: dict[date, int] = {}
    other_counts: dict[date, int] = {}
    for pk, start in qs.values_list("pk", "start"):
        counts = mine_counts if pk in mine_ids else other_counts
        d = et(start).date()
        counts[d] = counts.get(d, 0) + 1

    t, earliest = today(), earliest_day()
    out = Month(first=first)
    d = grid_start
    while d < grid_end:
        week = []
        for _ in range(7):
            week.append(CalendarDay(date=d, in_month=d.month == first.month, is_today=d == t,
                                    is_selected=d == selected, mine_count=mine_counts.get(d, 0),
                                    other_count=other_counts.get(d, 0), out_of_range=d < earliest))
            d += timedelta(days=1)
        out.weeks.append(week)
    return out


def day_agenda(me: User, day: date) -> tuple[list[Event], list[Event]]:
    """(your events, also happening) on `day`, each soonest first. "Also happening" is every other
    event you can see that day: ones you haven't RSVP'd to and aren't hosting. Empty for a day
    before earliest_day()."""
    if day < earliest_day():
        return [], []
    events = list(_between(me, start_of_day(day), start_of_day(day + timedelta(days=1))))
    mine_ids = set(Event.objects.filter(pk__in=[e.pk for e in events]).filter(mine_q(me)).values_list("pk", flat=True))
    return [e for e in events if e.pk in mine_ids], [e for e in events if e.pk not in mine_ids]
