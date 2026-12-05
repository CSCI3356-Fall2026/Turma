"""/dashboard through the test client: sign-in, a brand-new account, ranges, tabs and navigation."""

from django.test import TestCase

from events.models import RSVP

from .test_user_stats import UserStatsBase, at, event, student


class DashboardAccessTests(TestCase):
    def test_needs_sign_in(self):
        r = self.client.get("/dashboard")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/welcome", r["Location"])


class DashboardPageTests(UserStatsBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.me)

    def test_a_new_account_sees_empty_states_not_errors(self):
        self.client.force_login(student("fresh"))
        r = self.client.get("/dashboard")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "No events in this period", count=2)  # both shells
        self.assertContains(r, "No hosted events in this period", count=2)
        self.assertContains(r, "Find events")
        self.assertContains(r, '<option value="30d" selected>')
        self.assertContains(r, "Sep 18 – Oct 17, 2025 · compared with Aug 19 – Sep 17, 2025")
        self.assertNotContains(r, "data-trend")

    def test_going_tab_with_activity(self):
        ev = event(self.host, at(10, 2), "Hack night", tags=["Coding", "AI"], club=self.club.pk)
        RSVP.objects.create(event=ev, user=self.me)
        RSVP.objects.create(event=event(self.host, at(10, 30), "Later"), user=self.me)
        r = self.client.get("/dashboard")
        self.assertContains(r, "data-trend", count=2)
        self.assertContains(r, "Code Club")
        self.assertContains(r, "your club")
        self.assertContains(r, "your interest")
        html = r.content.decode()
        self.assertIn('<div class="an-stat-label">Coming up</div>\n  <div class="an-stat-value">1</div>', html)
        self.assertIn('id="m-an-hosting" role="tabpanel" class="an-panel" hidden', html)

    def test_hosting_tab_ranges_and_top_events(self):
        ev = event(self.me, at(9, 1), "Study jam", capacity=4)
        for g in self.guests[:2]:
            RSVP.objects.create(event=ev, user=g)
        r = self.client.get("/dashboard", {"tab": "hosting", "range": "custom", "from": "2025-08-01", "to": "2025-09-30"})
        html = r.content.decode()
        self.assertIn('id="d-an-attending" role="tabpanel" class="an-panel" hidden', html)
        self.assertIn('<input type="hidden" name="tab" value="hosting">', html)
        self.assertIn('href="/events/%s"' % ev.pk, html)
        self.assertIn("Study jam", html)
        self.assertIn("50%", html)  # 2 of 4 seats
        self.assertIn("Aug 1 – Sep 30, 2025", html)

    def test_club_events_count_as_hosted_even_without_rsvps(self):
        self.client.force_login(self.host)
        event(self.host, at(10, 2), "Club meeting", club=self.club.pk)
        r = self.client.get("/dashboard", {"tab": "hosting"})
        self.assertContains(r, "Posted for a club", count=2)
        self.assertContains(r, "Events you hosted over time", count=2)
        self.assertContains(r, 'class="an-seg s2"', count=2)  # in the chart in both shells

    def test_bad_input_falls_back(self):
        r = self.client.get("/dashboard", {"range": "custom", "from": "2025-10-09", "to": "2025-10-01", "tab": "nope"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "The start date has to be before the end date.")
        self.assertContains(r, 'id="d-an-hosting" role="tabpanel" class="an-panel" hidden')
        self.assertContains(self.client.get("/dashboard", {"range": "all", "compare": "zzz"}), "All time")

    def test_navigation(self):
        r = self.client.get("/dashboard")
        self.assertContains(r, '<a class="side-link on" href="/dashboard" aria-current="page">')
        self.assertContains(r, 'css/analytics.css')
        self.assertContains(r, 'js/analytics.js')
        home = self.client.get("/events")
        self.assertContains(home, 'href="/dashboard"')  # sidebar and the account menu
        self.assertNotContains(home, 'css/analytics.css')
