"""analytics.user_stats: what counts as going to / hosting an event, per period, and the
breakdowns. Demo clock: Fri Oct 17, 2025, 5:30pm ET; the default period is Sep 18 – Oct 17."""

from datetime import date, datetime, timedelta

from django.db import connection
from django.http import QueryDict
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from accounts import services as accounts
from accounts.models import User
from clubs import services as clubs
from core import clock
from core.clock import ET
from events.models import RSVP, Event, WaitlistEntry

from . import periods
from .user_stats import earliest_day, user_dashboard


def student(key: str, **extra) -> User:
    fields = {"class_year": "2027", "major": "Computer Science", "interests": ["Coding", "Running", "Music"],
              "onboarding_complete": True}
    return User.objects.create_user(
        username=f"{key}@bc.edu", email=f"{key}@bc.edu", name=key.title(), initials=key[0].upper(),
        **(fields | extra),
    )


def at(month: int, day: int, hour: int = 19, year: int = 2025) -> datetime:
    return datetime(year, month, day, hour, tzinfo=ET)


def event(host: User, start: datetime, title: str = "Event", *, tags=("Coding",), club=None, capacity=None) -> Event:
    return Event.objects.create(title=title, start=start, end=start + timedelta(hours=2), location="Gasson 100",
                                interest_tags=list(tags), created_by=host, host_club_id=club, capacity=capacity)


def dash(me: User, query: str = ""):
    return user_dashboard(me, periods.parse_range(QueryDict(query), today=date(2025, 10, 17)))


class DemoClockReset:
    """Put the demo clock back to Fri Oct 17, 2025, 5:30pm before the class's data is made: other
    apps' tests move it forward (clock.advance) and some don't move it back, and these tests count
    on today being Oct 17. Once per class, not per test: resetting again would move "now" back
    before rows setUpTestData just wrote."""

    @classmethod
    def setUpClass(cls):
        clock.reset()
        super().setUpClass()


class UserStatsBase(DemoClockReset, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.me = student("me")
        cls.host = student("host")
        cls.guests = [student(f"guest{i}") for i in range(4)]
        cls.club = clubs.create_club(cls.host, name="Code Club", category="Tech & science", description="We code.")
        clubs.join(cls.me, cls.club)
        cls.other_club = clubs.create_club(cls.host, name="Chess Club", category="Games & fandom", description="Chess.")

    def going(self, ev, *users):
        for u in users:
            RSVP.objects.create(event=ev, user=u)


class EmptyAccountTests(UserStatsBase):
    def test_a_new_account_gets_zeros_not_errors(self):
        d = dash(student("fresh"))
        self.assertFalse(d.has_activity)
        self.assertEqual((d.attending.events.value, d.attending.events.prev), (0, 0))
        self.assertEqual(d.attending.events.direction, "flat")
        self.assertIsNone(d.attending.events.pct)
        self.assertFalse(d.attending.by_club)
        self.assertTrue(d.attending.trend.empty)
        self.assertEqual(len(d.attending.trend.values), 30)
        self.assertIsNone(d.hosting.average)
        self.assertIsNone(d.hosting.fill_rate)
        self.assertEqual(d.hosting.top, [])


class AttendingTests(UserStatsBase):
    def test_counts_started_events_by_period_with_upcoming_separate(self):
        inside = [event(self.host, at(10, 1)), event(self.host, at(10, 17, 9))]  # this morning counts
        for ev in inside:
            self.going(ev, self.me)
        self.going(event(self.host, at(9, 1)), self.me)  # previous 30 days
        self.going(event(self.host, at(7, 1)), self.me)  # neither
        self.going(event(self.host, at(10, 17, 20)), self.me)  # tonight: not started
        self.going(event(self.host, at(10, 30)), self.me)
        full = event(self.host, at(10, 25), capacity=1)
        WaitlistEntry.objects.create(event=full, user=self.me)
        event(self.host, at(10, 5))  # no RSVP: not counted

        a = dash(self.me).attending
        self.assertEqual((a.events.value, a.events.prev, a.events.pct), (2, 1, 100))
        self.assertEqual((a.upcoming, a.waitlisted), (2, 1))
        self.assertEqual(a.trend.total, 2)
        self.assertEqual(sum(a.trend.prev), 1)
        self.assertEqual(a.trend.labels[0], "Sep 18")

    def test_by_club_tags_and_themes(self):
        self.going(event(self.host, at(10, 2), tags=["Coding", "AI"], club=self.club.pk), self.me)
        self.going(event(self.host, at(10, 3), tags=["Coding"], club=self.club.pk), self.me)
        self.going(event(self.host, at(10, 4), tags=["Board Games"], club=self.other_club.pk), self.me)
        self.going(event(self.host, at(10, 5), tags=["Music", "Art"]), self.me)
        self.going(event(self.host, at(9, 10), tags=["Coding"], club=self.club.pk), self.me)  # previous

        a = dash(self.me).attending
        self.assertEqual((a.clubs.value, a.clubs.prev), (2, 1))
        rows = {r.label: r for r in a.by_club.rows}
        self.assertEqual([r.label for r in a.by_club.rows], ["Code Club", "Chess Club", "Personal events"])
        self.assertEqual((rows["Code Club"].count, rows["Code Club"].prev), (2, 1))
        self.assertTrue(rows["Code Club"].highlight)
        self.assertEqual(rows["Code Club"].note, "your club")
        self.assertFalse(rows["Chess Club"].highlight)
        self.assertEqual(a.by_club.share(rows["Code Club"]), 50)

        tags = {r.label: r for r in a.by_tag.rows}
        self.assertEqual(tags["Coding"].count, 2)
        self.assertEqual(tags["Coding"].prev, 1)
        self.assertTrue(tags["Coding"].highlight)  # one of my interests
        self.assertFalse(tags["AI"].highlight)
        self.assertEqual(a.by_tag.total, 4)  # shares are of events, not tags
        themes = {r.label: r.count for r in a.by_theme.rows}
        self.assertEqual(themes, {"Tech & science": 2, "Games & fandom": 1, "Arts & creativity": 1})

    def test_long_tag_lists_are_cut_and_counted_not_summed(self):
        tags = ["Coding", "AI", "Music", "Art", "Dance", "Theater", "Writing", "Fashion", "Anime", "Comics"]
        for i, tag in enumerate(tags):
            self.going(event(self.host, at(10, 1 + i), tags=[tag]), self.me)
        by_tag = dash(self.me).attending.by_tag
        self.assertEqual(len(by_tag.rows), 8)  # an event has up to 3 tags: an "Other" sum would double-count
        self.assertNotIn("Other", [r.label for r in by_tag.rows])
        self.assertEqual(by_tag.folded, 2)

    def test_no_comparison_for_all_time(self):
        self.going(event(self.host, at(10, 2)), self.me)
        a = dash(self.me, "range=all").attending
        self.assertEqual(a.events.value, 1)
        self.assertIsNone(a.events.prev)
        self.assertEqual(a.events.direction, "")
        self.assertIsNone(a.trend.prev)
        self.assertIsNone(a.by_tag.rows[0].prev)

    def test_custom_range_edges_are_whole_et_days(self):
        self.going(event(self.host, at(10, 1, 0)), self.me)  # midnight starting Oct 1: in
        self.going(event(self.host, at(10, 2, 23)), self.me)  # 11pm Oct 2 ET (Oct 3 in UTC): in
        self.going(event(self.host, at(10, 3, 0)), self.me)  # out
        a = dash(self.me, "range=custom&from=2025-10-01&to=2025-10-02").attending
        self.assertEqual(a.events.value, 2)


class HostingTests(UserStatsBase):
    def test_guests_capacity_waitlists_and_top_events(self):
        g = self.guests
        small = event(self.host, at(10, 2), "Small", capacity=2)
        self.going(small, g[0], g[1])
        WaitlistEntry.objects.create(event=small, user=g[2])  # wanted in, never got a seat
        big = event(self.host, at(10, 9), "Big", capacity=10, club=self.club.pk)
        self.going(big, g[0], g[1], g[2], self.me)
        open_ = event(self.host, at(10, 12), "Open")  # no capacity
        self.going(open_, g[3])
        event(self.host, at(10, 14), "Nobody")
        earlier = event(self.host, at(9, 5), "Earlier")
        self.going(earlier, g[0])
        later = event(self.host, at(10, 24), "Later")
        self.going(later, g[0], g[1])

        h = dash(self.host).hosting
        self.assertEqual((h.events.value, h.events.prev), (4, 1))
        self.assertEqual((h.rsvps.value, h.rsvps.prev), (7, 1))
        self.assertAlmostEqual(h.average.value, 7 / 4)
        self.assertEqual(h.average.prev, 1)
        self.assertAlmostEqual(h.fill_rate.value, 6 / 12 * 100)  # 2/2 + 4/10 seats
        self.assertIsNone(h.fill_rate.prev)  # nothing had a capacity before
        self.assertEqual(h.fill_rate.direction, "")
        self.assertEqual((h.full_events.value, h.waitlisted.value), (1, 1))
        self.assertEqual([(t.title, t.going) for t in h.top], [("Big", 4), ("Small", 2), ("Open", 1)])
        self.assertEqual((h.upcoming_events, h.upcoming_rsvps), (1, 2))
        self.assertEqual((h.trend.total, sum(h.trend.prev)), (7, 1))

    def test_personal_and_club_events_are_split_and_both_charted(self):
        # A club event nobody RSVP'd to still counts as hosted, and shows in the events chart.
        event(self.host, at(10, 2), "Club meeting", club=self.club.pk)
        event(self.host, at(10, 2, 21), "Second club thing", club=self.other_club.pk)
        event(self.host, at(10, 9), "Game night")
        event(self.host, at(9, 9), "Earlier", club=self.club.pk)
        h = dash(self.host).hosting
        self.assertEqual((h.events.value, h.personal.value, h.for_clubs.value), (3, 1, 2))
        self.assertEqual((h.personal.prev, h.for_clubs.prev), (0, 1))
        t = h.events_trend
        self.assertEqual([p.label for p in t.parts], ["Personal", "For a club"])
        oct2, oct9 = t.labels.index("Oct 2"), t.labels.index("Oct 9")
        self.assertEqual((t.parts[0].values[oct2], t.parts[1].values[oct2], t.values[oct2]), (0, 2, 2))
        self.assertEqual((t.parts[0].values[oct9], t.values[oct9]), (1, 1))
        self.assertEqual((t.total, sum(t.prev)), (3, 1))
        self.assertEqual(h.trend.total, 0)  # no RSVPs: the RSVP chart alone would have been empty

    def test_staff_demo_and_blocked_guests_are_not_counted(self):
        ev = event(self.host, at(10, 2))
        staff = student("staff", is_staff=True)
        demo = student("demo", is_demo=True)
        self.going(ev, self.guests[0], self.guests[1], staff, demo)
        accounts.block(self.host, self.guests[1])
        self.assertEqual(dash(self.host).hosting.rsvps.value, 1)

    def test_only_your_own_events(self):
        self.going(event(self.host, at(10, 2)), self.guests[0])
        self.assertEqual(dash(self.me).hosting.events.value, 0)

    def test_query_count_does_not_grow_with_events(self):
        for i in range(3):
            self.going(event(self.host, at(10, 1 + i), club=self.club.pk), self.guests[i])
        with CaptureQueriesContext(connection) as few:
            dash(self.host)
        for i in range(10):
            self.going(event(self.host, at(10, 5 + i), tags=["Music", "Art"], club=self.other_club.pk), *self.guests)
            RSVP.objects.create(event=event(self.me, at(10, 5 + i)), user=self.host)
        with CaptureQueriesContext(connection) as many:
            dash(self.host)
        self.assertEqual(len(few), len(many))


class EarliestDayTests(UserStatsBase):
    def test_all_time_starts_when_you_joined_or_your_first_hosted_event(self):
        me = student("newbie")
        self.assertEqual(earliest_day(me), clock.now().astimezone(ET).date())
        event(me, at(8, 20))  # e.g. a club event handed over from a deleted account
        self.assertEqual(earliest_day(me), date(2025, 8, 20))
