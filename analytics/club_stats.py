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
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from django.db.models import Min, Q

from accounts.models import CLASS_YEAR_CHOICES, Connection, User
from clubs.models import Announcement, Club, ClubMessage, MembershipSpell
from core.clock import now
from core.fmt import et
from events.models import RSVP, Event

from .event_stats import EventTotals, TopEvent, event_rows, top_events, window
from .filters import NO_YEAR
from .insights import Grid, lead_times, share, share_change, week_grid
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
    retention: Change | None = None  # % of members at the start still in at the end
    stayed: int = 0
    engaged: Change | None = None  # % of members at the end who RSVP'd to a club event in the period
    activation: Change | None = None  # % of people who joined in the period who came to an event within 30 days
    tenure_months: float | None = None  # how long current members have been in, on average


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


# ---------------------------------------------------------------- filters on people

@dataclass(frozen=True)
class PeopleFilter:
    """Narrow to people by class year (NO_YEAR = not listed) and/or a public interest."""
    year: str = ""
    interest: str = ""

    def __bool__(self) -> bool:
        return bool(self.year or self.interest)

    def matches(self, class_year: str, interests, privacy: str) -> bool:
        if self.year and (class_year or NO_YEAR) != self.year:
            return False
        # Interests only count when shown to everyone, as everywhere else on this page.
        return not self.interest or (privacy in PUBLIC and self.interest in (interests or []))


def filter_spells(spells: list[Spell], people: PeopleFilter) -> list[Spell]:
    """Only the history of people matching the filter (deleted accounts have no profile: out)."""
    if not people:
        return spells
    ids = {s.user_id for s in spells if s.user_id}
    keep = {u["pk"] for u in User.objects.filter(pk__in=ids).values("pk", "class_year", "interests", "privacy_bio_interests")
            if people.matches(u["class_year"], u["interests"], u["privacy_bio_interests"])}
    return [s for s in spells if s.user_id in keep]


# ---------------------------------------------------------------- events and who comes

@dataclass
class ClubEvents(EventTotals):
    trend: Trend | None = None  # RSVPs per bucket, by event start
    top: list[TopEvent] | None = None
    by_tag: Breakdown | None = None  # RSVPs by event tag: which topics draw people
    people_filtered: bool = False  # RSVP numbers are only the filtered people's; seat numbers don't apply
    lead: Breakdown | None = None  # how long before events people RSVP'd
    best_time: Grid | None = None  # average RSVPs by weekday × time of day
    tag_avg: Breakdown | None = None  # average RSVPs per event carrying each tag
    by_poster: Breakdown | None = None  # events each officer posted (names: officers only see this page)
    announcements: Change | None = None
    chat_messages: Change | None = None


def _rsvps_by_tag(rows: list[dict]) -> Counter:
    out = Counter()
    for e in rows:
        for tag in set(e["interest_tags"] or []):
            out[tag] += e["going_n"]
    return out


def _tag_averages(rows: list[dict]) -> Breakdown:
    """Average RSVPs per event for each tag, best first: which topics draw people, not just
    which you use most."""
    n, total = Counter(), Counter()
    for e in rows:
        for tag in set(e["interest_tags"] or []):
            n[tag] += 1
            total[tag] += e["going_n"]
    keys = sorted(n, key=lambda k: (-total[k] / n[k], -n[k], k))[:TOP_ROWS]
    return Breakdown([Row(k, total[k] / n[k], note=f"{n[k]} event{'s' * (n[k] != 1)}") for k in keys],
                     sum(n.values()), folded=max(0, len(n) - TOP_ROWS))


def _by_poster(club: Club, rows: list[dict]) -> Breakdown:
    """Events posted per person among today's officers and president; anyone else (a former
    officer) is grouped, unnamed."""
    leaders = dict(club.memberships.filter(role__in=["officer", "president"]).values_list("user_id", "user__name"))
    counts = Counter(e["created_by_id"] if e["created_by_id"] in leaders else "" for e in rows)
    return breakdown(counts, None, len(rows), label=lambda k: leaders.get(k) or "Former officers")


def _activity(club: Club, period: Period | None) -> tuple[int, int] | None:
    """(announcements, club chat messages) posted in the period: counts only, never content."""
    if period is None:
        return None
    a, b = window(period)
    return (Announcement.objects.filter(club=club, created_at__gte=a, created_at__lt=b).count(),
            ClubMessage.objects.filter(club=club, created_at__gte=a, created_at__lt=b).count())


def club_event_rows(club: Club, period: Period | None, event_id: str = "") -> list[dict]:
    """The club's events that started in the period (just one with `event_id`), with RSVP counts."""
    events = Event.objects.filter(host_club_id=club.pk)
    if event_id:
        events = events.filter(pk=event_id)
    return event_rows(events, period)


def _rsvp_rows(club: Club, period: Period | None, event_id: str, people: PeopleFilter) -> list[dict]:
    """Counted RSVPs to the club's events in the period, with what the filters and the mix need."""
    if period is None:
        return []
    a, b = window(period)
    qs = RSVP.objects.filter(event__host_club_id=club.pk, event__start__gte=a, event__start__lt=b,
                             user__is_staff=False, user__is_demo=False)
    if event_id:
        qs = qs.filter(event_id=event_id)
    rows = qs.values("user_id", "event_id", "event__start", "created_at", "user__class_year", "user__interests",
                     "user__privacy_bio_interests")
    return [r for r in rows if not people or people.matches(
        r["user__class_year"], r["user__interests"], r["user__privacy_bio_interests"])]


def _with_filtered_counts(events: list[dict], rsvps: list[dict]) -> list[dict]:
    per_event = Counter(r["event_id"] for r in rsvps)
    return [dict(e, going_n=per_event[e["id"]], waiting_n=0) for e in events]


def club_events(cur_events, prev_events, cur_rsvps, prev_rsvps, people: PeopleFilter, tb: TrendBuckets,
                compared: bool) -> ClubEvents:
    if people:  # count only the matching people's RSVPs
        cur_events = _with_filtered_counts(cur_events, cur_rsvps)
        prev_events = _with_filtered_counts(prev_events, prev_rsvps)
    base = EventTotals.compare(cur_events, prev_events if compared else None)
    if people:
        base.fill_rate = base.full_events = base.waitlisted = None
    return ClubEvents(
        **vars(base),
        trend=tb.weighted([(e["start"], e["going_n"]) for e in cur_events],
                          [(e["start"], e["going_n"]) for e in prev_events] if compared else None),
        top=top_events(cur_events),
        by_tag=breakdown(_rsvps_by_tag(cur_events), _rsvps_by_tag(prev_events) if compared else None,
                         base.rsvps.value, multi=True),
        people_filtered=bool(people),
        lead=lead_times([(r["created_at"], r["event__start"]) for r in cur_rsvps],
                        [(r["created_at"], r["event__start"]) for r in prev_rsvps] if compared else None),
        best_time=week_grid(((e["start"], e["going_n"]) for e in cur_events), kind="avg"),
        tag_avg=_tag_averages(cur_events),
    )


@dataclass
class Audience:
    member_rsvps: Change  # RSVPs from people who were members when the event started
    guest_rsvps: Change  # ...and from everyone else
    attendees: Change  # different people who RSVP'd to at least one event
    repeat: Change  # of them, people who came to two or more
    class_year: Breakdown | None = None  # of the different people (None: too few to show)
    interests: Breakdown | None = None  # of those who show interests to everyone
    interests_shared: int = 0
    connected_rsvps: Change | None = None  # non-member RSVPs from people connected to a member
    unconnected_rsvps: Change | None = None  # ...and from people with no connection to the club

    @property
    def member_share(self) -> float | None:
        total = self.member_rsvps.value + self.guest_rsvps.value
        return self.member_rsvps.value / total * 100 if total else None


def connected_to(people: set[str], group: set[str]) -> set[str]:
    """Which of `people` have an accepted connection with anyone in `group` (one query)."""
    if not people or not group:
        return set()
    rows = Connection.objects.filter(status=Connection.ACCEPTED).filter(
        Q(from_user_id__in=people, to_user_id__in=group) | Q(to_user_id__in=people, from_user_id__in=group)
    ).values_list("from_user_id", "to_user_id")
    return {a if a in people else b for a, b in rows}


def _audience(rsvps: list[dict], spells: list[Spell], club_people: set[str]) -> dict:
    by_user = defaultdict(list)
    for s in spells:
        if s.user_id:
            by_user[s.user_id].append(s)
    members = guests = 0
    per_person = Counter()
    profile = {}
    guest_rsvps = []  # user ids, one per non-member RSVP
    for r in rsvps:
        per_person[r["user_id"]] += 1
        profile[r["user_id"]] = r
        if any(s.active_at(r["event__start"]) for s in by_user.get(r["user_id"], ())):
            members += 1
        else:
            guests += 1
            guest_rsvps.append(r["user_id"])
    # Non-members reached through the club: connected to anyone who has been a member (whatever
    # the filters), so a class-year filter doesn't hide links to members of other years.
    linked = connected_to(set(guest_rsvps), club_people)
    public = [p for p in profile.values() if p["user__privacy_bio_interests"] in PUBLIC]
    return {"members": members, "guests": guests, "people": len(per_person),
            "connected": sum(1 for g in guest_rsvps if g in linked),
            "unconnected": sum(1 for g in guest_rsvps if g not in linked),
            "repeat": sum(1 for n in per_person.values() if n >= 2),
            "years": Counter(p["user__class_year"] or "" for p in profile.values()),
            "interests": Counter(i for p in public for i in set(p["user__interests"] or [])),
            "n_interests": len(public)}


def audience(cur_rsvps, prev_rsvps, spells: list[Spell], compared: bool, club_people: set[str] = frozenset()) -> Audience:
    cur = _audience(cur_rsvps, spells, club_people)
    prev = _audience(prev_rsvps, spells, club_people) if compared else {}
    return Audience(
        member_rsvps=change(cur["members"], prev.get("members")),
        guest_rsvps=change(cur["guests"], prev.get("guests")),
        attendees=change(cur["people"], prev.get("people")),
        repeat=change(cur["repeat"], prev.get("repeat")),
        class_year=private_breakdown(cur["years"], prev.get("years"), cur["people"], label=year_label, order=YEAR_ORDER),
        interests=private_breakdown(cur["interests"], prev.get("interests"), cur["n_interests"], multi=True),
        interests_shared=cur["n_interests"],
        connected_rsvps=change(cur["connected"], prev.get("connected")),
        unconnected_rsvps=change(cur["unconnected"], prev.get("unconnected")),
    )


# ---------------------------------------------------------------- by class year

@dataclass
class YearRow:
    label: str
    members: Change  # members at the end of the period
    came: int  # of them, how many RSVP'd to a club event in the period
    engaged: float | None  # came / members, %
    people: Change  # different people from this year who RSVP'd (members or not)
    rsvps: Change  # their RSVPs


def year_table(spells: list[Spell], sel: Selection, cur_rsvps: list[dict], prev_rsvps: list[dict],
               compared: bool) -> list[YearRow]:
    """Membership and attendance side by side for each class year (class year is public). A year
    with fewer than MIN_GROUP people in total (members and attendees) folds into "Other years"."""
    def counts(period, rsvps):
        ids = {s.user_id for s in spells if s.user_id and s.active_at(window(period)[1])}
        years = dict(User.objects.filter(pk__in=ids).values_list("pk", "class_year"))
        out = defaultdict(lambda: {"members": set(), "people": set(), "rsvps": 0})
        for uid, y in years.items():
            out[y or ""]["members"].add(uid)
        for r in rsvps:
            y = r["user__class_year"] or ""
            out[y]["people"].add(r["user_id"])
            out[y]["rsvps"] += 1
        return out

    cur = counts(sel.period, cur_rsvps)
    prev = counts(sel.compare, prev_rsvps) if compared else {}
    shown = [y for y in YEAR_ORDER if len(cur[y]["members"] | cur[y]["people"]) >= MIN_GROUP] if cur else []
    rest = [y for y in list(cur) if y not in shown and (cur[y]["members"] or cur[y]["people"])]

    def row(label, keys):
        members = set().union(*(cur[k]["members"] for k in keys))
        people = set().union(*(cur[k]["people"] for k in keys))
        came = len(members & people)

        def p(field):
            if not compared:
                return None
            vals = [prev[k][field] for k in keys if k in prev]
            return sum(len(v) if isinstance(v, set) else v for v in vals)

        return YearRow(label, change(len(members), p("members")), came, share(came, len(members)),
                       change(len(people), p("people")),
                       change(sum(cur[k]["rsvps"] for k in keys), p("rsvps")))

    rows = [row(year_label(y), [y]) for y in shown]
    if rest:
        rows.append(row("Other years", rest))
    return rows


# ---------------------------------------------------------------- where to branch out

@dataclass
class BranchOut:
    """Interests people already have that none of the club's events in the period were tagged
    with: ideas for what to host next. Same privacy rules (public interests, groups of 3+)."""
    covered: list[str]  # tags the club's events used in the period
    members: Breakdown | None  # current members' interests not covered
    attendees: Breakdown | None  # attendees' interests not covered (non-members included)


def _uncovered(counts: Counter, covered: set[str]) -> Counter:
    return Counter({k: n for k, n in counts.items() if k not in covered})


def branch_out(spells: list[Spell], sel: Selection, all_events: list[dict], cur_rsvps: list[dict]) -> BranchOut:
    covered = {t for e in all_events for t in (e["interest_tags"] or [])}
    members = _profiles(members_at(spells, window(sel.period)[1]))
    shows = [m for m in members if m["privacy_bio_interests"] in PUBLIC]
    member_interests = Counter(i for m in shows for i in set(m["interests"] or []))
    people = {r["user_id"]: r for r in cur_rsvps}
    public = [p for p in people.values() if p["user__privacy_bio_interests"] in PUBLIC]
    attendee_interests = Counter(i for p in public for i in set(p["user__interests"] or []))
    return BranchOut(
        covered=sorted(covered),
        members=private_breakdown(_uncovered(member_interests, covered), None, len(shows), multi=True),
        attendees=private_breakdown(_uncovered(attendee_interests, covered), None, len(public), multi=True),
    )


# ---------------------------------------------------------------- membership health

ACTIVATION_DAYS = 30


def _health(club: Club, spells: list[Spell], period: Period | None, rsvps: list[dict]) -> dict | None:
    """Retention, engagement and new-member activation for one period. `rsvps` are the period's
    counted RSVPs to the club's events (any event)."""
    if period is None:
        return None
    a, b = window(period)
    at_start, at_end = members_at(spells, a), members_at(spells, b)
    came = {r["user_id"] for r in rsvps}
    joiners = [s for s in spells if s.user_id and a <= s.joined_at < b]
    went = defaultdict(list)
    if joiners:
        for uid, start in (RSVP.objects.filter(event__host_club_id=club.pk, event__start__lt=now(),
                                               user_id__in={s.user_id for s in joiners})
                           .values_list("user_id", "event__start")):
            went[uid].append(start)
    activated = {s.user_id for s in joiners
                 if any(s.joined_at <= t < s.joined_at + timedelta(days=ACTIVATION_DAYS) for t in went[s.user_id])}
    return {
        "start": len(at_start), "stayed": len(at_start & at_end),
        "end": len(at_end), "engaged": len(at_end & came),
        "joined": len({s.user_id for s in joiners}), "activated": len(activated),
    }


def _tenure_months(spells: list[Spell], t: datetime) -> float | None:
    days = [(t - s.joined_at).days for s in spells if s.active_at(t)]
    return sum(days) / len(days) / 30.44 if days else None


# ---------------------------------------------------------------- everything

@dataclass
class ClubDashboard:
    selection: Selection
    membership: Membership
    mix: MemberMix
    events: ClubEvents
    audience: Audience
    branch_out: BranchOut
    event_compared: bool  # False when one event is picked: a single event has no "before"
    years: list[YearRow] = field(default_factory=list)  # membership and attendance by class year


def club_dashboard(club: Club, sel: Selection, *, event_id: str = "", people: PeopleFilter = PeopleFilter()) -> ClubDashboard:
    tb = TrendBuckets.for_selection(sel)
    every_spell = club_spells(club)
    spells = filter_spells(every_spell, people)
    compared = sel.compare is not None and not event_id
    cur_events = club_event_rows(club, sel.period, event_id)
    prev_events = club_event_rows(club, sel.compare, event_id) if compared else []
    cur_rsvps = _rsvp_rows(club, sel.period, event_id, people)
    prev_rsvps = _rsvp_rows(club, sel.compare, event_id, people) if compared else []
    all_events = cur_events if not event_id else club_event_rows(club, sel.period)
    m = membership(club, spells, sel, tb)
    # Health looks at every club event in the period, even with one event picked.
    any_cur = _rsvp_rows(club, sel.period, "", people) if event_id else cur_rsvps
    any_prev = _rsvp_rows(club, sel.compare, "", people) if sel.compare is not None else []
    h, hp = _health(club, spells, sel.period, any_cur), _health(club, spells, sel.compare, any_prev) or {}
    m.stayed = h["stayed"]
    m.retention = share_change(h["stayed"], h["start"], hp.get("stayed"), hp.get("start"))
    m.engaged = share_change(h["engaged"], h["end"], hp.get("engaged"), hp.get("end"))
    m.activation = share_change(h["activated"], h["joined"], hp.get("activated"), hp.get("joined"))
    m.tenure_months = _tenure_months(spells, window(sel.period)[1])
    ev = club_events(cur_events, prev_events, cur_rsvps, prev_rsvps, people, tb, compared)
    ev.by_poster = _by_poster(club, cur_events)
    act, act_p = _activity(club, sel.period), _activity(club, sel.compare)
    ev.announcements = change(act[0], act_p[0] if act_p else None)
    ev.chat_messages = change(act[1], act_p[1] if act_p else None)
    return ClubDashboard(
        sel, m, member_mix(spells, sel),
        ev,
        audience(cur_rsvps, prev_rsvps, spells, compared, {s.user_id for s in every_spell if s.user_id}),
        branch_out(spells, sel, all_events, cur_rsvps),
        compared,
        year_table(spells, sel, cur_rsvps, prev_rsvps, compared),
    )
