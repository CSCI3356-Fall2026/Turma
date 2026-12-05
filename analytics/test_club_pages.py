"""/clubs/<id>/insights through the test client: who may see it, the privacy copy and both tabs."""

from django.test import TestCase

from clubs import services as clubs
from clubs.models import MembershipSpell
from events.models import RSVP

from .test_user_stats import DemoClockReset, at, event, student


class ClubInsightsPageTests(DemoClockReset, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.president = student("pres")
        cls.officer = student("officer")
        cls.member = student("member")
        cls.outsider = student("outsider")
        cls.club = clubs.create_club(cls.president, name="Code Club", category="Tech & science", description="We code.")
        clubs.join(cls.officer, cls.club)
        clubs.set_role(cls.president, cls.club, cls.officer, "officer")
        clubs.join(cls.member, cls.club)
        cls.url = f"/clubs/{cls.club.pk}/insights"

    def get(self, user, **params):
        self.client.force_login(user)
        return self.client.get(self.url, params)

    def test_officers_and_the_president_only(self):
        self.assertEqual(self.get(self.president).status_code, 200)
        self.assertEqual(self.get(self.officer).status_code, 200)
        self.assertEqual(self.get(self.member).status_code, 404)
        self.assertEqual(self.get(self.outsider).status_code, 404)
        self.client.force_login(self.president)
        self.assertEqual(self.client.get("/clubs/c_nope/insights").status_code, 404)

    def test_insights_button_for_officers_on_the_club_page(self):
        self.client.force_login(self.officer)
        self.assertContains(self.client.get(f"/clubs/{self.club.pk}"), f'href="{self.url}"')
        self.client.force_login(self.member)
        self.assertNotContains(self.client.get(f"/clubs/{self.club.pk}"), f'href="{self.url}"')

    def test_members_tab_with_privacy_rules(self):
        r = self.get(self.president)
        self.assertContains(r, "Only officers and the president can see this page.", count=2)
        self.assertContains(r, "Members over time", count=2)
        self.assertContains(r, "Class of 2027")  # three members, all public
        self.assertContains(r, "Based on the 3 of 3 members who show their interests to everyone.")
        self.assertContains(r, '<a class="side-link on" href="/clubs" aria-current="page">')
        # One member stops showing interests to everyone: only 2 left, so interests hide.
        self.member.privacy_bio_interests = "connections"
        self.member.save()
        r = self.get(self.president)
        self.assertContains(r, "Fewer than 3 members show their interests to everyone, so this is hidden.")

    def test_every_group_too_small_says_so(self):
        for user, year in ((self.president, "2026"), (self.officer, "2027"), (self.member, "2028")):
            user.class_year = year
            user.save()
        self.assertContains(self.get(self.president), "No class year has 3 or more members yet.")

    def test_events_tab(self):
        r = self.get(self.officer, tab="events")
        self.assertContains(r, "No club events in this period", count=2)
        MembershipSpell.objects.filter(club=self.club).update(joined_at=at(8, 1))  # members since August
        ev = event(self.officer, at(10, 2), "Hack night", tags=["Coding"], club=self.club.pk, capacity=4)
        RSVP.objects.create(event=ev, user=self.member)
        RSVP.objects.create(event=ev, user=self.outsider)
        r = self.get(self.officer, tab="events")
        html = r.content.decode()
        self.assertIn('id="d-an-members" role="tabpanel" class="an-panel" hidden', html)
        self.assertIn("Hack night", html)
        self.assertIn("50% of RSVPs this period came from members.", html)
        self.assertIn('<input type="hidden" name="tab" value="events">', html)
