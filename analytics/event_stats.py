"""Event numbers shared by both dashboards: which guests count, each hosted event's RSVPs and
leftover waitlist, and the totals and rates built from them."""

from dataclasses import dataclass
from datetime import datetime

from django.db.models import Count, Q, QuerySet

from core.clock import now
from events.models import Event

from .periods import Change, Period, change
from .stats import change_of, ratio

TOP_EVENTS = 5


def window(period: Period) -> tuple[datetime, datetime]:
    """The period's start, and its end or now if sooner: only events that have started count."""
    return period.start, min(period.end, now())


def counted_guests(prefix: str, hidden: set[str] = frozenset()) -> Q:
    """Filter for guest rows (RSVPs / waitlist entries, via `prefix`) that count toward stats:
    not staff, not the demo account, not someone hidden by a block (`hidden`)."""
    q = Q(**{f"{prefix}__user__is_staff": False, f"{prefix}__user__is_demo": False})
    return q & ~Q(**{f"{prefix}__user_id__in": hidden}) if hidden else q


def event_rows(events: QuerySet[Event], period: Period | None, hidden: set[str] = frozenset()) -> list[dict]:
    """Each of `events` that started in the period: id, title, start, capacity, interest_tags,
    host_club_id, visibility, created_by_id, going_n (counted RSVPs) and waiting_n (counted waitlist
    entries left over). One query."""
    if period is None:
        return []
    a, b = window(period)
    return list(
        events.filter(start__gte=a, start__lt=b)
        .annotate(going_n=Count("rsvps", filter=counted_guests("rsvps", hidden), distinct=True),
                  waiting_n=Count("waitlist", filter=counted_guests("waitlist", hidden), distinct=True))
        .order_by("start", "pk")
        .values("id", "title", "start", "capacity", "interest_tags", "host_club_id", "visibility", "created_by_id",
                "going_n", "waiting_n")
    )


def totals(rows: list[dict]) -> dict:
    capped = [e for e in rows if e["capacity"]]
    seats = sum(e["capacity"] for e in capped)
    rsvps = sum(e["going_n"] for e in rows)
    return {
        "events": len(rows),
        "rsvps": rsvps,
        "average": ratio(rsvps, len(rows)),
        "fill_rate": ratio(sum(min(e["going_n"], e["capacity"]) for e in capped) * 100, seats),
        "full": sum(1 for e in capped if e["going_n"] >= e["capacity"]),
        "waitlisted": sum(e["waiting_n"] for e in rows),
    }


@dataclass
class TopEvent:
    id: str
    title: str
    start: datetime
    going: int
    capacity: int | None


def top_events(rows: list[dict], n: int = TOP_EVENTS) -> list[TopEvent]:
    """The best-attended events (most recent first on ties), skipping ones nobody RSVP'd to."""
    best = sorted(rows, key=lambda e: (-e["going_n"], -e["start"].timestamp()))[:n]
    return [TopEvent(e["id"], e["title"], e["start"], e["going_n"], e["capacity"]) for e in best if e["going_n"]]


@dataclass
class EventTotals:
    events: Change
    rsvps: Change
    average: Change | None  # RSVPs per event (None with no events this period)
    fill_rate: Change | None  # % of seats taken across events with a capacity (None if none had one)
    full_events: Change  # events that reached capacity
    waitlisted: Change  # people still on a waitlist when the event started: demand left unseated

    @classmethod
    def compare(cls, cur_rows: list[dict], prev_rows: list[dict] | None) -> "EventTotals":
        cur, prev = totals(cur_rows), totals(prev_rows) if prev_rows is not None else {}
        return cls(
            events=change(cur["events"], prev.get("events")),
            rsvps=change(cur["rsvps"], prev.get("rsvps")),
            average=change_of(cur["average"], prev.get("average")),
            fill_rate=change_of(cur["fill_rate"], prev.get("fill_rate")),
            full_events=change(cur["full"], prev.get("full")),
            waitlisted=change(cur["waitlisted"], prev.get("waitlisted")),
        )
