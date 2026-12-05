"""analytics.club_stats: membership over time, the private member mix and club event audiences.
Demo clock: Fri Oct 17, 2025, 5:30pm ET. Default period Sep 18 – Oct 17; compared with Aug 19 – Sep 17."""

from datetime import date, datetime, timedelta

from django.http import QueryDict
from django.test import TestCase

from clubs import services as clubs
from clubs.models import JoinRequest, MembershipSpell
from events.models import RSVP, Event

from . import periods
from .club_stats import MIN_GROUP, club_dashboard, earliest_day
from .test_user_stats import DemoClockReset, at, event, student


def dash(club, query: str = ""):
    return club_dashboard(club, periods.parse_range(QueryDict(query), today=date(2025, 10, 17)))


class ClubStatsBase(DemoClockReset, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.president = student("pres")
        cls.club = clubs.create_club(cls.president, name="Code Club", category="Tech & science", description="We code.")
        MembershipSpell.objects.all().delete()  # each test writes the history it needs

    def history(self, user, joined: datetime, left: datetime | None = None):
        return MembershipSpell.objects.create(club=self.club, user=user, joined_at=joined, left_at=left)

    def members(self, n: int, joined=None, **profile):
        out = []
        for _ in range(n):
            self._n = getattr(self, "_n", 0) + 1
            u = student(f"m{self._n}")
            for k, v in profile.items():
                setattr(u, k, v)
            u.save()
            self.history(u, joined or at(8, 1))
            out.append(u)
        return out


class EmptyClubTests(ClubStatsBase):
    def test_a_new_club_gets_zeros_and_hidden_mix(self):
        d = dash(self.club)
        self.assertEqual(d.membership.members.value, 0)
        self.assertEqual(len(d.membership.trend.values), 30)
        self.assertIsNone(d.mix.class_year)
        self.assertIsNone(d.mix.interests)
        self.assertEqual(d.events.events.value, 0)
        self.assertIsNone(d.events.average)
        self.assertFalse(d.events.by_tag)
        self.assertIsNone(d.audience.member_share)


class MembershipTests(ClubStatsBase):
    def test_members_joins_and_departures_per_period(self):
        a, b, c, d_, staff, demo = (student(k) for k in ("a", "b", "c", "d", "staffer", "demoer"))
        staff.is_staff = True
        staff.save()
        demo.is_demo = True
        demo.save()
        self.history(a, at(8, 1))
        self.history(b, at(9, 1), left=at(10, 1))
        self.history(c, at(10, 5))
        self.history(d_, at(8, 25))
        self.history(None, at(8, 1))  # a deleted account: still a head in the count
        self.history(staff, at(8, 1))
        self.history(demo, at(9, 20))
        JoinRequest.objects.create(club=self.club, user=student("waiting"))

        m = dash(self.club).membership
        self.assertEqual((m.members.value, m.members.prev), (4, 4))  # a c d deleted / a b d deleted
        self.assertEqual((m.joined.value, m.joined.prev), (1, 2))
        self.assertEqual((m.left.value, m.left.prev), (1, 0))
        self.assertEqual((m.net.value, m.net.prev), (0, 2))
        self.assertEqual(m.pending, 1)
        self.assertEqual(m.trend.values[-1], 4)
        self.assertEqual(m.trend.values[0], 4)  # end of Sep 18: a b d deleted
        self.assertEqual(m.trend.prev[0], 2)  # end of Aug 19: a, deleted

    def test_rejoining_counts_once_at_a_time(self):
        a = student("a")
        self.history(a, at(8, 1), left=at(9, 25))
        self.history(a, at(10, 2))
        m = dash(self.club).membership
        self.assertEqual((m.members.value, m.joined.value, m.left.value), (1, 1, 1))


class MemberMixTests(ClubStatsBase):
    def test_class_year_counts_everyone_small_groups_fold_into_other(self):
        self.members(3, class_year="2027")
        self.members(1, class_year="2028")
        self.members(1, class_year="Grad")
        mix = dash(self.club).mix
        self.assertEqual(mix.members, 5)
        self.assertEqual([(r.label, r.count) for r in mix.class_year.rows], [("Class of 2027", 3), ("Other", 2)])

    def test_interests_and_majors_only_count_what_members_show_everyone(self):
        self.members(4, interests=["Coding", "AI", "Music"], major="Computer Science")
        self.members(1, interests=["Coding", "Art", "Music"], major="Computer Science",
                     privacy_bio_interests="connections", privacy_major_minor="connections")
        self.members(2, interests=["Coding", "Dance", "Film"], privacy_major_minor="connections")
        mix = dash(self.club).mix
        self.assertEqual((mix.members, mix.interests_shared, mix.majors_shared), (7, 6, 4))
        interests = {r.label: r.count for r in mix.interests.rows}
        self.assertEqual(interests["Coding"], 6)  # not 7: one keeps interests to connections
        self.assertEqual(interests["AI"], 4)
        self.assertNotIn("Other", interests)  # people list several: a summed "Other" would overcount
        self.assertEqual(mix.interests.folded, 2)  # Dance and Film: each under 3 people (Art isn't public)
        self.assertNotIn("Art", interests)
        self.assertEqual(mix.interests.total, 6)
        self.assertEqual([(r.label, r.count) for r in mix.majors.rows], [("Computer Science", 4)])

    def test_too_few_sharing_hides_the_whole_breakdown(self):
        self.members(MIN_GROUP - 1, interests=["Coding", "AI", "Music"])
        self.members(3, privacy_bio_interests="connections", privacy_major_minor="connections")
        mix = dash(self.club).mix
        self.assertIsNone(mix.interests)
        self.assertIsNone(mix.majors)
        self.assertIsNotNone(mix.class_year)  # 5 members: class year is public

    def test_small_comparison_counts_are_hidden_too(self):
        self.members(3, class_year="2027")  # since August
        self.members(2, class_year="2028")
        self.members(2, class_year="2028", joined=at(10, 1))  # now 4, before 2
        self.members(3, class_year="2026", joined=at(10, 2))  # now 3, before 0
        rows = {r.label: r for r in dash(self.club).mix.class_year.rows}
        self.assertEqual((rows["Class of 2027"].count, rows["Class of 2027"].prev), (3, 3))
        self.assertEqual((rows["Class of 2028"].count, rows["Class of 2028"].prev), (4, None))
        self.assertEqual((rows["Class of 2026"].count, rows["Class of 2026"].prev), (3, 0))
        self.assertEqual(list(rows), ["Class of 2026", "Class of 2027", "Class of 2028"])  # year order

    def test_deleted_accounts_count_as_members_but_not_in_the_mix(self):
        self.members(3, class_year="2027")
        self.history(None, at(8, 1))
        d = dash(self.club)
        self.assertEqual(d.membership.members.value, 4)
        self.assertEqual(d.mix.members, 3)


class ClubEventTests(ClubStatsBase):
    def test_totals_audience_and_tags(self):
        member, late_joiner, guest, regular = (student(k) for k in ("member", "late", "guest", "regular"))
        self.history(member, at(8, 1))
        self.history(regular, at(8, 1))
        self.history(late_joiner, at(10, 10))
        club = self.club.pk
        first = event(self.president, at(10, 2), "Hack night", tags=["Coding", "AI"], club=club, capacity=4)
        second = event(self.president, at(10, 12), "Talk", tags=["AI"], club=club)
        before = event(self.president, at(9, 2), "Kickoff", tags=["Coding"], club=club)
        elsewhere = event(self.president, at(10, 3), "Personal thing")  # not the club's
        for ev, users in ((first, [member, late_joiner, guest, regular]), (second, [late_joiner, regular]),
                          (before, [member]), (elsewhere, [member, guest])):
            for u in users:
                RSVP.objects.create(event=ev, user=u)

        d = dash(self.club)
        e = d.events
        self.assertEqual((e.events.value, e.events.prev), (2, 1))
        self.assertEqual((e.rsvps.value, e.rsvps.prev), (6, 1))
        self.assertEqual(e.full_events.value, 1)
        self.assertEqual([t.title for t in e.top], ["Hack night", "Talk"])
        tags = {r.label: r for r in e.by_tag.rows}
        self.assertEqual((tags["AI"].count, tags["Coding"].count, tags["Coding"].prev), (6, 4, 1))

        a = d.audience
        # late_joiner was a guest at Hack night (Oct 2) and a member by the Talk (Oct 12).
        self.assertEqual((a.member_rsvps.value, a.guest_rsvps.value), (4, 2))
        self.assertEqual((a.member_rsvps.prev, a.guest_rsvps.prev), (1, 0))
        self.assertAlmostEqual(a.member_share, 4 / 6 * 100)
        self.assertEqual((a.attendees.value, a.repeat.value), (4, 2))  # late_joiner and regular came twice


class EarliestDayTests(ClubStatsBase):
    def test_all_time_reaches_back_to_the_first_member_or_event(self):
        self.assertEqual(earliest_day(self.club), date(2025, 10, 17))  # created today (demo clock)
        self.history(student("old"), at(6, 1))
        self.assertEqual(earliest_day(self.club), date(2025, 6, 1))
        event(self.president, at(5, 1), club=self.club.pk)
        self.assertEqual(earliest_day(self.club), date(2025, 5, 1))
