"""analytics.insights and the extra insights on both dashboards: timing (weekday × time of day,
how far ahead people RSVP), streaks, returning guests, and club retention / engagement /
activation. Demo clock: Fri Oct 17, 2025 (default period Sep 18 – Oct 17, before: Aug 19 – Sep 17)."""

from datetime import date, datetime, timedelta

from django.template import Context, Template
from django.test import SimpleTestCase

from clubs import services as clubs
from clubs.models import MembershipSpell
from core.clock import ET
from events.models import RSVP

from . import insights
from .club_stats import club_dashboard
from .test_filters import sel
from .test_user_stats import UserStatsBase, at, event, student
from .user_stats import user_dashboard


def t(month, day, hour=19):
    return datetime(2025, month, day, hour, tzinfo=ET)


class HelperTests(SimpleTestCase):
    def test_week_grid_counts_and_best_slot(self):
        g = insights.week_grid([(t(10, 2), 1), (t(10, 9), 1), (t(10, 9, 9), 1), (t(10, 4, 14), 1)])  # Thu eve x2
        cells = dict(g.rows)
        self.assertEqual([c.text for c in cells["Thu"]], ["1", "", "2"])
        self.assertEqual(cells["Thu"][2].level, 4)
        self.assertEqual(cells["Sat"][1].text, "1")
        self.assertEqual(g.best, "Thursday evening")
        self.assertTrue(insights.week_grid([]).empty)

    def test_week_grid_averages(self):
        g = insights.week_grid([(t(10, 2), 4), (t(10, 9), 1), (t(10, 3), 2)], kind="avg")
        self.assertEqual(dict(g.rows)["Thu"][2].text, "2.5")
        self.assertEqual(dict(g.rows)["Thu"][2].n, 2)
        self.assertEqual(g.best, "Thursday evening")

    def test_dayparts_use_boston_time(self):
        self.assertEqual(insights.daypart(t(10, 2, 11)), 0)
        self.assertEqual(insights.daypart(t(10, 2, 12)), 1)
        self.assertEqual(insights.daypart(t(10, 2, 17)), 2)

    def test_lead_times(self):
        start = t(10, 10)
        b = insights.lead_times([(start - timedelta(hours=2), start), (start - timedelta(days=2), start),
                                 (start - timedelta(days=6), start), (start - timedelta(days=12), start)], [])
        self.assertEqual([(r.label, r.count, r.prev) for r in b.rows],
                         [("Same day", 1, 0), ("1–3 days before", 1, 0), ("4–7 days before", 1, 0),
                          ("More than a week before", 1, 0)])
        self.assertFalse(insights.lead_times([]))

    def test_streaks(self):
        today = date(2025, 10, 17)  # a Friday; this week starts Mon Oct 13
        weeks = [t(10, 14), t(10, 8), t(9, 30), t(9, 10), t(9, 3), t(8, 27), t(8, 20)]
        self.assertEqual(insights.week_streaks(weeks, today), insights.Streak(3, 4))
        # Nothing yet this week still counts the run up to last week.
        self.assertEqual(insights.week_streaks(weeks[1:], today).current, 2)
        self.assertEqual(insights.week_streaks([t(9, 1)], today), insights.Streak(0, 1))
        self.assertEqual(insights.week_streaks([], today), insights.Streak(0, 0))

    def test_grid_component(self):
        g = insights.week_grid([(t(10, 2), 3)], kind="avg")
        html = Template('{% load dashboard %}{% grid g lead="Best:" %}').render(Context({"g": g}))
        self.assertIn("Best: <b>Thursday evening</b>.", html)
        self.assertIn('<td class="lv4" title="1 event">3</td>', html)
        self.assertIn("Average RSVPs per event.", html)
        empty = Template('{% load dashboard %}{% grid g empty="Nothing yet." %}').render(Context({"g": insights.week_grid([])}))
        self.assertIn("Nothing yet.", empty)


class PersonalInsightTests(UserStatsBase):
    def test_going_streak_and_busiest(self):
        for when in (at(10, 14), at(10, 8), at(9, 30)):  # three weeks running, up to this week
            RSVP.objects.create(event=event(self.host, when), user=self.me)
        a = user_dashboard(self.me, sel()).attending
        self.assertEqual((a.streak.current, a.streak.longest), (3, 3))
        self.assertEqual(a.busiest.best, "Tuesday evening")  # Oct 14 + Sep 30 are Tuesdays

    def test_hosting_lead_returning_and_best_time(self):
        g = self.guests
        earlier = event(self.host, at(8, 1))
        RSVP.objects.create(event=earlier, user=g[0])
        ev = event(self.host, at(10, 9))  # Thursday evening
        RSVP.objects.create(event=ev, user=g[0], created_at=at(10, 9, 10))  # same day
        RSVP.objects.create(event=ev, user=g[1], created_at=at(9, 25))  # two weeks ahead
        h = user_dashboard(self.host, sel()).hosting
        self.assertEqual([r.count for r in h.lead.rows], [1, 0, 0, 1])
        self.assertEqual((h.returning.value, h.first_time.value), (1, 1))
        self.assertEqual(h.best_time.best, "Thursday evening")
        self.assertEqual(dict(h.best_time.rows)["Thu"][2].text, "2")


class ClubHealthTests(UserStatsBase):
    def test_retention_engagement_activation_and_tenure(self):
        club = clubs.create_club(student("pres"), name="Film", category="Arts & creativity", description="Films.")
        MembershipSpell.objects.filter(club=club).delete()
        stay, go, idle, newbie, slow = (student(k) for k in ("stay", "go", "idle", "newbie", "slow"))
        for u, joined, left in ((stay, at(8, 1), None), (go, at(8, 1), at(10, 1)), (idle, at(8, 1), None),
                                (newbie, at(9, 25), None), (slow, at(9, 25), None)):
            MembershipSpell.objects.create(club=club, user=u, joined_at=joined, left_at=left)
        ev = event(club.created_by, at(10, 2), club=club.pk)
        for u in (stay, newbie):
            RSVP.objects.create(event=ev, user=u)
        m = club_dashboard(club, sel()).membership
        self.assertEqual(m.stayed, 2)  # stay, idle (go left)
        self.assertAlmostEqual(m.retention.value, 2 / 3 * 100)
        self.assertAlmostEqual(m.engaged.value, 2 / 4 * 100)  # stay and newbie of 4 at the end
        self.assertEqual(m.activation.value, 50)  # newbie came within 30 days; slow didn't
        self.assertGreater(m.tenure_months, 1)


class AudienceInsightTests(UserStatsBase):
    def test_going_interests_friends_money_and_clubs(self):
        from decimal import Decimal

        from accounts.models import Connection

        friend = self.guests[0]
        Connection.objects.create(from_user=self.me, to_user=friend, status="accepted")
        coding = event(self.host, at(10, 2), tags=["Coding"])  # one of my interests
        dance = event(self.host, at(10, 3), tags=["Dance"])
        dance.price = Decimal("12.50")
        dance.save()
        for ev in (coding, dance):
            RSVP.objects.create(event=ev, user=self.me)
        RSVP.objects.create(event=dance, user=friend)
        clubs.leave(self.me, self.club)
        # Date it explicitly: the clock can read the same instant as the leave (Windows timer steps).
        MembershipSpell.objects.filter(user=self.me, club=self.club).update(left_at=at(10, 1))
        a = user_dashboard(self.me, sel()).attending
        self.assertEqual((a.matched.value, a.discovered.value), (1, 1))
        self.assertEqual([r.label for r in a.new_tags.rows], ["Dance"])
        self.assertEqual(a.with_friends.value, 1)
        self.assertEqual((a.paid.value, a.spent.value), (1, 12.5))
        self.assertEqual(a.clubs_left.value, 1)

    def test_hosting_network_visibility_and_guest_years(self):
        from accounts.models import Connection

        Connection.objects.create(from_user=self.host, to_user=self.guests[0], status="accepted")
        open_ = event(self.host, at(10, 2))
        mine = event(self.host, at(10, 3))
        mine.visibility = "connections"
        mine.save()
        for g in self.guests[:3]:
            RSVP.objects.create(event=open_, user=g)
        RSVP.objects.create(event=mine, user=self.guests[0])
        h = user_dashboard(self.host, sel()).hosting
        self.assertEqual(h.from_network.value, 50)  # 2 of 4 RSVPs from the one connection
        rows = {r.label: (r.count, r.note) for r in h.by_visibility.rows}
        self.assertEqual(rows, {"Anyone": (3, "1 event"), "Connections only": (1, "1 event")})
        self.assertEqual([(r.label, r.count) for r in h.guest_years.rows], [("Class of 2027", 3)])

    def test_club_tag_averages_posters_and_activity(self):
        from clubs.models import Announcement, ClubMessage

        officer = self.guests[3]
        clubs.join(officer, self.club)
        clubs.set_role(self.host, self.club, officer, "officer")
        big = event(self.host, at(10, 2), tags=["Coding"], club=self.club.pk)
        small = event(officer, at(10, 3), tags=["Coding", "Music"], club=self.club.pk)
        once = event(self.me, at(10, 4), tags=["Art"], club=self.club.pk)  # I'm a plain member now
        for g in self.guests[:3]:
            RSVP.objects.create(event=big, user=g)
        RSVP.objects.create(event=small, user=self.guests[0])
        for g in self.guests[:3]:
            RSVP.objects.create(event=once, user=g)
        Announcement.objects.create(club=self.club, author=self.host, text="Hi", created_at=at(10, 5))
        ClubMessage.objects.create(club=self.club, sender=self.host, text="Hey", created_at=at(10, 6))
        ClubMessage.objects.create(club=self.club, sender=self.host, text="Old", created_at=at(9, 6))
        e = club_dashboard(self.club, sel()).events
        avg = {r.label: (r.count, r.note) for r in e.tag_avg.rows}
        self.assertEqual(avg, {"Art": (3, "1 event"), "Coding": (2, "2 events"), "Music": (1, "1 event")})
        self.assertEqual([r.label for r in e.tag_avg.rows], ["Art", "Coding", "Music"])
        posters = {r.label: r.count for r in e.by_poster.rows}
        self.assertEqual(posters, {"Host": 1, "Guest3": 1, "Former officers": 1})
        self.assertEqual((e.announcements.value, e.chat_messages.value, e.chat_messages.prev), (1, 1, 1))

    def test_money_format(self):
        from . import charts
        from .periods import change

        self.assertEqual(charts.fmt_value(12.5, "money"), "$12.50")
        self.assertEqual(charts.fmt_value(30, "money"), "$30")
        self.assertEqual(charts.fmt_delta(change(30, 20), "money"), "+$10 (+50%)")


class ConnectionAndYearTests(UserStatsBase):
    def test_hosting_rsvps_from_connections_and_others(self):
        from accounts.models import Connection

        Connection.objects.create(from_user=self.guests[0], to_user=self.host, status="accepted")
        ev = event(self.host, at(10, 2))
        for g in self.guests[:3]:
            RSVP.objects.create(event=ev, user=g)
        RSVP.objects.create(event=event(self.host, at(9, 2)), user=self.guests[0])  # the period before
        h = user_dashboard(self.host, sel()).hosting
        self.assertEqual((h.from_connections.value, h.from_others.value), (1, 2))
        self.assertEqual((h.from_connections.prev, h.from_others.prev), (1, 0))
        t = h.trend_by_network
        self.assertEqual([p.label for p in t.parts], ["From your connections", "From others"])
        oct2 = t.labels.index("Oct 2")
        self.assertEqual((t.parts[0].values[oct2], t.parts[1].values[oct2]), (1, 2))
        self.assertEqual(sum(t.prev), 1)

    def test_club_guests_connected_to_a_member_or_not(self):
        from accounts.models import Connection

        MembershipSpell.objects.filter(club=self.club).update(joined_at=at(8, 1))
        friend_of_member, stranger = self.guests[0], self.guests[1]
        Connection.objects.create(from_user=self.me, to_user=friend_of_member, status="accepted")  # me: a member
        ev = event(self.host, at(10, 2), club=self.club.pk)
        for u in (self.me, friend_of_member, stranger):
            RSVP.objects.create(event=ev, user=u)
        a = club_dashboard(self.club, sel()).audience
        self.assertEqual((a.member_rsvps.value, a.connected_rsvps.value, a.unconnected_rsvps.value), (1, 1, 1))

    def test_class_year_table(self):
        from clubs.models import Club

        club = Club.objects.get(pk=self.club.pk)
        MembershipSpell.objects.filter(club=club).delete()
        seniors = [student(f"sr{i}", class_year="2026") for i in range(3)]
        lone = student("grad", class_year="Grad")
        for u in seniors + [lone]:
            MembershipSpell.objects.create(club=club, user=u, joined_at=at(8, 1))
        ev = event(self.host, at(10, 2), club=club.pk)
        for u in seniors[:2] + self.guests[:3]:  # guests are Class of 2027, not members
            RSVP.objects.create(event=ev, user=u)
        RSVP.objects.create(event=event(self.host, at(10, 3), club=club.pk), user=seniors[0])
        rows = {r.label: r for r in club_dashboard(club, sel()).years}
        self.assertEqual(list(rows), ["Class of 2026", "Class of 2027", "Other years"])
        sr = rows["Class of 2026"]
        self.assertEqual((sr.members.value, sr.came, round(sr.engaged), sr.people.value, sr.rsvps.value),
                         (3, 2, 67, 2, 3))
        self.assertEqual((sr.members.prev, sr.rsvps.prev), (3, 0))
        self.assertEqual((rows["Class of 2027"].members.value, rows["Class of 2027"].people.value), (0, 3))
        self.assertEqual(rows["Other years"].members.value, 1)  # the one grad student, folded

    def test_class_year_table_renders(self):
        self.client.force_login(self.host)
        MembershipSpell.objects.filter(club=self.club).update(joined_at=at(8, 1))
        ev = event(self.host, at(10, 2), club=self.club.pk)
        for g in self.guests[:3]:
            RSVP.objects.create(event=ev, user=g)
        r = self.client.get(f"/clubs/{self.club.pk}/insights", {"tab": "events"})
        self.assertContains(r, "Members and attendance by class year", count=2)
        self.assertContains(r, '<th scope="row">Class of 2027</th>')
        self.assertContains(r, "Connected to a member")
        self.client.force_login(self.host)
        self.assertContains(self.client.get("/dashboard", {"tab": "hosting"}), "RSVPs from others")
