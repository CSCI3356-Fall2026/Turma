"""Dashboard filters: club insights by event, class year and interest (plus where to branch out),
and your dashboard by club, interest and event. Demo clock: Fri Oct 17, 2025; default period
Sep 18 – Oct 17 compared with Aug 19 – Sep 17."""

from datetime import date

from django.http import QueryDict

from clubs import services as clubs
from clubs.models import MembershipSpell
from events.models import RSVP

from . import periods
from .club_stats import PeopleFilter, club_dashboard
from .filters import NO_YEAR, PERSONAL, event_filter, interest_filter, year_filter
from .test_user_stats import UserStatsBase, at, event, student
from .user_stats import UserFilter, club_options, user_dashboard


def sel(query: str = ""):
    return periods.parse_range(QueryDict(query), today=date(2025, 10, 17))


class FilterOptionTests(UserStatsBase):
    def test_unknown_values_are_ignored(self):
        q = QueryDict("year=1999&interest=Knitting&event=e_nope")
        self.assertEqual(year_filter(q).value, "")
        self.assertEqual(interest_filter(q, "interest", "Interest").value, "")
        self.assertEqual(event_filter(q, []).value, "")
        self.assertEqual(year_filter(QueryDict("year=none")).value_text, "Year not listed")
        self.assertEqual(interest_filter(QueryDict("interest=Coding"), "interest", "x").value_text, "Coding")


class ClubFilterTests(UserStatsBase):
    """The club (Code Club, host = president) with members of two class years."""

    def setUp(self):
        super().setUp()
        MembershipSpell.objects.filter(club=self.club).update(joined_at=at(8, 1))
        self.seniors = [student(f"senior{i}", class_year="2026", interests=["Coding", "Hiking", "Photography"]) for i in range(3)]
        self.firsties = [student(f"first{i}", class_year="2029", interests=["Music", "Dance", "Photography"]) for i in range(3)]
        for u in self.seniors + self.firsties:
            clubs.join(u, self.club)
        MembershipSpell.objects.filter(club=self.club).update(joined_at=at(8, 1))
        self.hack = event(self.host, at(10, 2), "Hack night", tags=["Coding"], club=self.club.pk, capacity=10)
        self.jam = event(self.host, at(10, 9), "Jam", tags=["Music"], club=self.club.pk)
        for u in self.seniors:
            RSVP.objects.create(event=self.hack, user=u)
        for u in self.firsties:
            RSVP.objects.create(event=self.jam, user=u)
        RSVP.objects.create(event=self.jam, user=self.seniors[0])

    def dash(self, **kw):
        return club_dashboard(self.club, sel(), **kw)

    def test_year_filter_narrows_members_and_attendance(self):
        d = self.dash(people=PeopleFilter(year="2029"))
        self.assertEqual(d.membership.members.value, 3)
        self.assertEqual((d.events.rsvps.value, d.audience.attendees.value), (3, 3))
        self.assertTrue(d.events.people_filtered)
        self.assertIsNone(d.events.fill_rate)  # seats aren't about one class year
        self.assertEqual([t.title for t in d.events.top], ["Jam"])
        rows = {r.label: r.count for r in d.audience.class_year.rows}
        self.assertEqual(rows, {"Class of 2029": 3})

    def test_interest_filter_counts_only_public_interests(self):
        self.seniors[1].privacy_bio_interests = "connections"
        self.seniors[1].save()
        d = self.dash(people=PeopleFilter(interest="Coding"))
        # the host and me list Coding too (test default interests) but aren't in the club's RSVPs
        self.assertEqual(d.audience.attendees.value, 2)  # seniors 0 and 2; senior 1 keeps it private
        self.assertEqual(d.events.rsvps.value, 3)  # senior 0 went to both

    def test_event_filter_and_no_comparison_for_one_event(self):
        d = self.dash(event_id=self.jam.pk)
        self.assertFalse(d.event_compared)
        self.assertEqual((d.events.events.value, d.events.rsvps.value), (1, 4))
        self.assertIsNone(d.events.events.prev)
        self.assertIsNone(d.events.trend.prev)
        self.assertEqual(d.audience.member_rsvps.value, 4)
        self.assertIn("Coding", d.branch_out.covered)  # branching out looks at every event in the period

    def test_where_to_branch_out(self):
        b = self.dash().branch_out
        self.assertEqual(b.covered, ["Coding", "Music"])
        members = {r.label: r.count for r in b.members.rows}
        self.assertEqual(members["Photography"], 6)
        self.assertNotIn("Coding", members)
        self.assertNotIn("Running", members)  # only 2 people list it (me and the host): under 3
        attendees = {r.label: r.count for r in b.attendees.rows}
        self.assertEqual(attendees, {"Photography": 6, "Hiking": 3, "Dance": 3})


class UserFilterTests(UserStatsBase):
    def dash(self, user, **kw):
        return user_dashboard(user, sel(), UserFilter(**kw))

    def test_club_and_tag_filters_on_going(self):
        RSVP.objects.create(event=event(self.host, at(10, 2), tags=["Coding"], club=self.club.pk), user=self.me)
        RSVP.objects.create(event=event(self.host, at(10, 3), tags=["Music"], club=self.club.pk), user=self.me)
        RSVP.objects.create(event=event(self.host, at(10, 4), tags=["Coding"]), user=self.me)
        self.assertEqual(self.dash(self.me, club=self.club.pk).attending.events.value, 2)
        self.assertEqual(self.dash(self.me, club=PERSONAL).attending.events.value, 1)
        self.assertEqual(self.dash(self.me, tag="Coding").attending.events.value, 2)
        self.assertEqual(self.dash(self.me, club=self.club.pk, tag="Coding").attending.events.value, 1)
        self.assertIsNone(self.dash(self.me, club=PERSONAL).engagement)

    def test_engagement_with_a_club(self):
        went = event(self.host, at(10, 2), club=self.club.pk)
        event(self.host, at(10, 5), club=self.club.pk)  # skipped
        event(self.me, at(10, 6), club=self.club.pk)  # posted it myself (say I'm an officer)
        event(self.host, at(9, 6), club=self.club.pk)  # the previous period
        RSVP.objects.create(event=went, user=self.me)
        g = self.dash(self.me, club=self.club.pk).engagement
        self.assertEqual(g.name, "Code Club")
        self.assertEqual((g.held.value, g.went.value, g.posted.value), (3, 1, 1))
        self.assertEqual(g.rate.value, 50)  # 1 of the 2 I didn't post
        self.assertEqual((g.held.prev, g.rate.prev), (1, 0))

    def test_engagement_only_counts_events_you_can_see(self):
        event(self.host, at(10, 2), club=self.other_club.pk).__class__.objects.filter(
            host_club_id=self.other_club.pk).update(visibility="members")  # Chess Club, members only
        self.assertEqual(self.dash(self.me, club=self.other_club.pk).engagement.held.value, 0)

    def test_hosting_event_filter_and_focus(self):
        ev = event(self.host, at(10, 2), "Hack night", club=self.club.pk, capacity=5)
        event(self.host, at(10, 3), "Other")
        for g in self.guests[:3]:
            RSVP.objects.create(event=ev, user=g)
        d = self.dash(self.host, event=ev.pk)
        self.assertEqual((d.hosting.events.value, d.hosting.rsvps.value), (1, 3))
        self.assertIsNone(d.hosting.events.prev)
        self.assertEqual((d.focus.title, d.focus.going, d.focus.capacity), ("Hack night", 3, 5))
        self.assertEqual([(r.label, r.count) for r in d.focus.class_year.rows], [("Class of 2027", 3)])
        self.assertEqual(d.attending.events.value, 0)  # the event filter is for Hosting only

    def test_club_options(self):
        RSVP.objects.create(event=event(self.host, at(10, 2), club=self.other_club.pk), user=self.me)
        self.assertEqual([n for _, n in club_options(self.me)], ["Chess Club", "Code Club"])  # attended + member


class FilterPageTests(UserStatsBase):
    def test_dashboard_filters_render_and_clear(self):
        self.client.force_login(self.me)
        r = self.client.get("/dashboard", {"club": self.club.pk, "tag": "Coding", "tab": "attending"})
        html = r.content.decode()
        self.assertIn(f'<option value="{self.club.pk}" selected>Code Club</option>', html)
        self.assertIn("Only: Code Club · Coding", html)
        self.assertIn("You and Code Club", html)
        self.assertIn('href="?range=30d&amp;compare=prev&amp;tab=attending">Clear filters', html)
        self.assertIn("No events match these filters", html)
        r = self.client.get("/dashboard", {"club": "c_secret"})
        self.assertNotContains(r, "Clear filters")

    def test_club_insights_filters(self):
        MembershipSpell.objects.filter(club=self.club).update(joined_at=at(8, 1))
        self.client.force_login(self.host)
        r = self.client.get(f"/clubs/{self.club.pk}/insights", {"year": NO_YEAR, "tab": "events"})
        self.assertContains(r, "Only: Year not listed")
        self.assertContains(r, "Nothing matches these filters")
        ev = event(self.host, at(10, 2), "Hack night", club=self.club.pk)
        RSVP.objects.create(event=ev, user=self.me)
        r = self.client.get(f"/clubs/{self.club.pk}/insights", {"event": ev.pk, "tab": "events"})
        self.assertContains(r, "Hack night · Oct 2</option>")
        self.assertContains(r, "One event is picked, so there’s nothing earlier to compare it with.")
        self.assertContains(r, "Where to branch out")


class SeedHistoryTests(UserStatsBase):
    def test_seed_has_a_year_of_history_outside_the_past_window(self):
        from datetime import timedelta
        from io import StringIO

        from django.core.management import call_command

        from accounts.models import User
        from clubs.models import Club
        from core import clock
        from events.models import Event

        call_command("seed", stdout=StringIO())
        history = Event.objects.filter(pk__startswith="e_hist_")
        self.assertGreater(history.count(), 50)
        self.assertFalse(history.filter(end__gt=clock.now() - timedelta(days=31)).exists())
        self.assertTrue(MembershipSpell.objects.exclude(left_at=None).exists())
        jordan = User.objects.get(pk="u_jordan")
        d = user_dashboard(jordan, sel("range=12m"))
        self.assertGreater(d.attending.events.value, 5)
        self.assertGreater(d.hosting.events.value, 5)
        code = club_dashboard(Club.objects.get(pk="c_code"), sel("range=12m"))
        self.assertGreater(code.membership.left.value, 0)
        self.assertGreater(code.audience.member_rsvps.value, 0)
