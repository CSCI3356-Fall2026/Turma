"""Numbers for a club's insights page (/clubs/<id>/insights, officers only; the view checks that).

Members come from clubs.MembershipSpell: who was in the club at any moment, so growth and the
member mix can be compared across periods. Events are the ones posted under the club.

Privacy rules, which the page states:
  * Class year is always public on profiles, so every member counts toward it.
  * Interests count only members who show them to everyone (privacy_bio_interests), and majors
    only members who show their major to everyone (privacy_major_minor).
  * A breakdown needs at least MIN_GROUP members sharing it, and any group smaller than that is
    folded into "Other", so officers can't pick out one person. The same goes for comparison counts.
  * Attendance is only ever counted, never listed by name.
  * Profile details are today's (profiles keep no history); membership dates are historical.
  * Staff and the demo account are never counted. Deleted accounts still count toward headcounts
    (their history is anonymous) but toward no breakdown.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from django.db.models import Min

from accounts.models import CLASS_YEAR_CHOICES, User
from clubs.models import Club, MembershipSpell
from core.fmt import et
from events.models import RSVP, Event

from .event_stats import EventTotals, TopEvent, event_rows, top_events, window
from .periods import Change, Period, Selection, change
from .stats import TOP_ROWS, Breakdown, Row, Trend, TrendBuckets, breakdown

MIN_GROUP = 3  # smallest group of people a breakdown will show
PUBLIC = ("everyone", "bc")  # privacy levels any student can see
YEAR_ORDER = [y for y, _ in CLASS_YEAR_CHOICES] + [""]


# ---------------------------------------------------------------- membership over time

@dataclass(frozen=True)
class Spell:
    user_id: str | None
    joined_at: datetime
    left_at: datetime | None

    def active_at(self, t: datetime) -> bool:
        """In the club just before moment t."""
        return self.joined_at < t and (self.left_at is None or self.left_at >= t)


def club_spells(club: Club) -> list[Spell]:
    """The club's membership history, minus staff and the demo account."""
    rows = (MembershipSpell.objects.filter(club=club)
            .exclude(user__is_staff=True).exclude(user__is_demo=True)
            .values_list("user_id", "joined_at", "left_at"))
    return [Spell(*r) for r in rows]


def members_at(spells: list[Spell], t: datetime) -> set:
    """Who was in the club at t. Deleted accounts appear as distinct anonymous entries."""
    return {s.user_id or f"deleted-{i}" for i, s in enumerate(spells) if s.active_at(t)}


def earliest_day(club: Club) -> date:
    """Where "All time" starts: the club's creation, its first recorded member or first event."""
    first_spell = club.membership_spells.aggregate(first=Min("joined_at"))["first"]
    first_event = Event.objects.filter(host_club_id=club.pk).aggregate(first=Min("start"))["first"]
    return et(min(filter(None, [club.created_at, first_spell, first_event]))).date()


@dataclass
class Membership:
    members: Change  # at the end of the period
    joined: Change
    left: Change
    net: Change
    trend: Trend  # member count at the end of each bucket
    pending: int  # join requests waiting right now


def _flow(spells: list[Spell], period: Period | None) -> dict | None:
    if period is None:
        return None
    a, b = window(period)
    return {
        "members": len(members_at(spells, b)),
        "joined": sum(1 for s in spells if a <= s.joined_at < b),
        "left": sum(1 for s in spells if s.left_at is not None and a <= s.left_at < b),
    }


def membership(club: Club, spells: list[Spell], sel: Selection, tb: TrendBuckets) -> Membership:
    cur, prev = _flow(spells, sel.period), _flow(spells, sel.compare) or {}

    def net(f):
        return f["joined"] - f["left"] if f else None

    return Membership(
        members=change(cur["members"], prev.get("members")),
        joined=change(cur["joined"], prev.get("joined")),
        left=change(cur["left"], prev.get("left")),
        net=change(net(cur), net(prev)),
        trend=tb.sampled(lambda t: len(members_at(spells, t))),
        pending=club.join_requests.count(),
    )


# ---------------------------------------------------------------- who the members are

def year_label(y: str) -> str:
    return {"": "Not listed", "Grad": "Grad students"}.get(y, f"Class of {y}")


def _masked(n: int) -> int | None:
    """A comparison count, hidden (None) when it's a group too small to show."""
    return n if n == 0 or n >= MIN_GROUP else None


def private_breakdown(cur: Counter, prev: Counter | None, total: int, *, label=str, order=None,
                      top: int = TOP_ROWS, multi: bool = False) -> Breakdown | None:
    """A breakdown that never shows a group smaller than MIN_GROUP: those fold into "Other" (as do
    rows past `top`). None when fewer than MIN_GROUP people share this at all. `order` fixes the
    row order (e.g. class years); otherwise largest first. With `multi` (people list several
    interests), an "Other" sum would count people more than once, so folded values are only
    counted (`folded`), never summed."""
    if total < MIN_GROUP:
        return None
    keys = [k for k, n in cur.items() if n >= MIN_GROUP]
    if order is not None:
        keys.sort(key=lambda k: order.index(k) if k in order else len(order))
    else:
        keys.sort(key=lambda k: (-cur[k], label(k)))
    shown = keys[:top]
    rows = [Row(label(k), cur[k], _masked(prev.get(k, 0)) if prev is not None else None) for k in shown]
    if multi:
        return Breakdown(rows, total, folded=sum(1 for k in cur if k not in shown))
    other = sum(n for k, n in cur.items() if k not in shown)
    if other:
        rows.append(Row("Other", other, None))
    return Breakdown(rows, total)


@dataclass
class MemberMix:
    members: int  # counted members (deleted accounts have no profile)
    interests_shared: int  # of them, how many show their interests to everyone
    majors_shared: int
    class_year: Breakdown | None  # None = too few to show
    interests: Breakdown | None
    majors: Breakdown | None


def _profiles(ids: set) -> list[dict]:
    real = [i for i in ids if not str(i).startswith("deleted-")]
    return list(User.objects.filter(pk__in=real).values(
        "class_year", "interests", "major", "second_major", "privacy_bio_interests", "privacy_major_minor"))


def _mix_counts(profiles: list[dict]) -> dict:
    shows_interests = [p for p in profiles if p["privacy_bio_interests"] in PUBLIC]
    shows_major = [p for p in profiles if p["privacy_major_minor"] in PUBLIC]
    return {
        "years": Counter(p["class_year"] or "" for p in profiles),
        "interests": Counter(i for p in shows_interests for i in set(p["interests"] or [])),
        "majors": Counter(m for p in shows_major for m in {p["major"], p["second_major"]} if m),
        "n": len(profiles), "n_interests": len(shows_interests), "n_majors": len(shows_major),
    }


def member_mix(spells: list[Spell], sel: Selection) -> MemberMix:
    cur = _mix_counts(_profiles(members_at(spells, window(sel.period)[1])))
    prev = _mix_counts(_profiles(members_at(spells, window(sel.compare)[1]))) if sel.compare else None

    def p(key):
        return prev[key] if prev else None

    return MemberMix(
        members=cur["n"], interests_shared=cur["n_interests"], majors_shared=cur["n_majors"],
        class_year=private_breakdown(cur["years"], p("years"), cur["n"], label=year_label, order=YEAR_ORDER),
        interests=private_breakdown(cur["interests"], p("interests"), cur["n_interests"], multi=True),
        majors=private_breakdown(cur["majors"], p("majors"), cur["n_majors"], multi=True),
    )


# ---------------------------------------------------------------- events and who comes

@dataclass
class ClubEvents(EventTotals):
    trend: Trend | None = None  # RSVPs per bucket, by event start
    top: list[TopEvent] | None = None
    by_tag: Breakdown | None = None  # RSVPs by event tag: which topics draw people


def _rsvps_by_tag(rows: list[dict]) -> Counter:
    out = Counter()
    for e in rows:
        for tag in set(e["interest_tags"] or []):
            out[tag] += e["going_n"]
    return out


def club_events(club: Club, sel: Selection, tb: TrendBuckets) -> ClubEvents:
    events = Event.objects.filter(host_club_id=club.pk)
    cur, prev = event_rows(events, sel.period), event_rows(events, sel.compare)
    compared = sel.compare is not None
    base = EventTotals.compare(cur, prev if compared else None)
    return ClubEvents(
        **vars(base),
        trend=tb.weighted([(e["start"], e["going_n"]) for e in cur], [(e["start"], e["going_n"]) for e in prev]),
        top=top_events(cur),
        by_tag=breakdown(_rsvps_by_tag(cur), _rsvps_by_tag(prev) if compared else None, base.rsvps.value, multi=True),
    )


@dataclass
class Audience:
    member_rsvps: Change  # RSVPs from people who were members when the event started
    guest_rsvps: Change  # ...and from everyone else
    attendees: Change  # different people who RSVP'd to at least one event
    repeat: Change  # of them, people who came to two or more

    @property
    def member_share(self) -> float | None:
        total = self.member_rsvps.value + self.guest_rsvps.value
        return self.member_rsvps.value / total * 100 if total else None


def _audience(club: Club, spells: list[Spell], period: Period | None) -> dict | None:
    if period is None:
        return None
    a, b = window(period)
    rsvps = (RSVP.objects.filter(event__host_club_id=club.pk, event__start__gte=a, event__start__lt=b)
             .filter(user__is_staff=False, user__is_demo=False)
             .values_list("user_id", "event__start"))
    by_user = defaultdict(list)
    for s in spells:
        if s.user_id:
            by_user[s.user_id].append(s)
    members = guests = 0
    per_person = Counter()
    for user_id, start in rsvps:
        per_person[user_id] += 1
        if any(s.active_at(start) for s in by_user.get(user_id, ())):
            members += 1
        else:
            guests += 1
    return {"members": members, "guests": guests, "people": len(per_person),
            "repeat": sum(1 for n in per_person.values() if n >= 2)}


def audience(club: Club, spells: list[Spell], sel: Selection) -> Audience:
    cur, prev = _audience(club, spells, sel.period), _audience(club, spells, sel.compare) or {}
    return Audience(
        member_rsvps=change(cur["members"], prev.get("members")),
        guest_rsvps=change(cur["guests"], prev.get("guests")),
        attendees=change(cur["people"], prev.get("people")),
        repeat=change(cur["repeat"], prev.get("repeat")),
    )


# ---------------------------------------------------------------- everything

@dataclass
class ClubDashboard:
    selection: Selection
    membership: Membership
    mix: MemberMix
    events: ClubEvents
    audience: Audience


def club_dashboard(club: Club, sel: Selection) -> ClubDashboard:
    tb = TrendBuckets.for_selection(sel)
    spells = club_spells(club)
    return ClubDashboard(sel, membership(club, spells, sel, tb), member_mix(spells, sel),
                         club_events(club, sel, tb), audience(club, spells, sel))
