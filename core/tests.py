"""Calendar (spec §11.4) and Search (spec §11.11)."""

from django.core.management import call_command
from django.test import TestCase

from accounts.models import User
from clubs.models import Club
from core import clock
from core.search import search
from events.models import RSVP, Event


class CoreTestBase(TestCase):
    def setUp(self):
        clock.reset()
        call_command("seed", verbosity=0)
        self.me = User.objects.get(pk="u_jordan")
        self.client.force_login(self.me)


class CalendarTests(CoreTestBase):
    def titles(self, r) -> list[str]:
        return [row["item"].event.title for g in r.context["groups"] for row in g["rows"]]

    def test_renders_seed_agenda_both_layouts(self):
        r = self.client.get("/calendar")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        for copy in ["My calendar", 'aria-label="Browse events"', "October", "This week", "Next week", "Later",
                     "Acoustic Night at The Rat", "7pm · The Rat", "7pm · The Rat · hosted by Music Club",
                     "Sync to Google or Apple Calendar", "Sync to Google or Apple<", "Post an event",
                     'href="/calendar.ics" download="turma-calendar.ics"',
                     'data-toast="Calendar file downloaded. Open it to add to Google or Apple Calendar."',
                     '<span class="badge ok">Going</span>', '<span class="badge gold">Club</span>',
                     'class="side-link on" href="/calendar"']:
            self.assertIn(copy, html)
        groups = {g["name"]: [row["item"].event.pk for row in g["rows"]] for g in r.context["groups"]}
        self.assertEqual(groups["This week"], ["e_acoustic", "e_run_weekly"])
        self.assertEqual(groups["Next week"], ["e_pandas", "e_pancakes", "e_photo", "e_run_long"])
        self.assertEqual(groups["Later"], ["e_kaggle", "e_fenway", "e_marathon"])
        self.assertNotIn("Nothing on the calendar yet?", html)

    def test_kind_chips_filter(self):
        r = self.client.get("/calendar?kind=events")
        badges = {row["item"].badge for g in r.context["groups"] for row in g["rows"]}
        self.assertEqual(badges, {"Going"})
        r = self.client.get("/calendar?kind=club")
        badges = {row["item"].badge for g in r.context["groups"] for row in g["rows"]}
        self.assertEqual(badges, {"Club"})
        self.assertIn('class="chip on" href="?kind=club" aria-current="true">Club meetings', r.content.decode())

    def test_day_filter_and_show_all(self):
        r = self.client.get("/calendar?month=2025-10&day=2025-10-22")
        self.assertEqual(self.titles(r), ["Intro to Pandas workshop", "Study break: pancakes"])
        html = r.content.decode()
        self.assertIn("Show all", html)
        self.assertIn('href="?month=2025-10"', html)

    def test_month_navigation(self):
        r = self.client.get("/calendar?month=2025-11")
        self.assertIn("November", r.content.decode())
        self.assertEqual(r.context["cal"]["prev_url"], "?month=2025-10")

    def test_interested_badge(self):
        Event.objects.get(pk="e_watch").interested.add(self.me)
        r = self.client.get("/calendar")
        self.assertIn('<span class="badge">Interested</span>', r.content.decode())

    def test_empty_state(self):
        RSVP.objects.filter(user=self.me).delete()
        self.me.memberships.all().delete()
        Event.objects.filter(host_user=self.me).delete()
        r = self.client.get("/calendar")
        self.assertIn("Nothing on the calendar yet? RSVP to events or join clubs and they’ll show up here automatically.",
                      r.content.decode())

    def test_error_state(self):
        r = self.client.get("/calendar?fail=1")
        html = r.content.decode()
        self.assertIn("Couldn’t load events.", html)
        self.assertIn("Retry", html)
        self.client.get("/calendar?fail=0")

    def test_ics_download(self):
        r = self.client.get("/calendar.ics")
        self.assertEqual(r["Content-Disposition"], 'attachment; filename="turma-calendar.ics"')
        self.assertIn("Acoustic Night", r.content.decode())


class SearchMatchingTests(CoreTestBase):
    def test_substring_case_insensitive(self):
        res = search(self.me, "ACOUSTIC")
        self.assertEqual([e.pk for e in res.events], ["e_acoustic"])
        self.assertIn("l_guitar", [x.pk for x, _ in res.listings])
        res = search(self.me, "mini-fridge")
        self.assertEqual([x.pk for x, _ in res.listings], ["l_fridge"])
        self.assertTrue(res.listings[0][1])  # saved by Jordan

    def test_running(self):
        res = search(self.me, "running")
        self.assertIn("c_run", [h.club.pk for h in res.clubs])
        people = [h.user.pk for h in res.people]
        self.assertIn("u_mateo", people)
        self.assertNotIn("u_jordan", people)
        mateo = next(h for h in res.people if h.user.pk == "u_mateo")
        self.assertEqual(mateo.rel, "connected")

    def test_matches_host_place_and_category(self):
        self.assertIn("e_pandas", [e.pk for e in search(self.me, "data science society").events])
        self.assertIn("e_pandas", [e.pk for e in search(self.me, "fulton 310").events])
        self.assertIn("c_photo", [h.club.pk for h in search(self.me, "arts").clubs])
        self.assertIn("l_bike", [x.pk for x, _ in search(self.me, "bikes").listings])

    def test_sold_listings_excluded(self):
        self.assertEqual(search(self.me, "speaker").listings, [])
        self.assertEqual([x.pk for x, _ in search(self.me, "desk lamp").listings], ["l_lamp"])

    def test_blocks_respected(self):
        self.me.blocked.add(User.objects.get(pk="u_sarah"))
        res = search(self.me, "sarah")
        self.assertEqual(res.people, [])
        self.assertNotIn("l_fridge", [x.pk for x, _ in search(self.me, "fridge").listings])

    def test_pending_and_private_clubs_excluded(self):
        Club.objects.create(name="Secret Runners", initials="SR", category="Sports", bio="Running in secret.", status="pending")
        Club.objects.create(name="Quiet Runners", initials="QR", category="Sports", bio="Running quietly.",
                            status="approved", privacy="private")
        names = [h.club.name for h in search(self.me, "runners").clubs]
        self.assertEqual(names, [])

    def test_invite_only_events_hidden(self):
        Event.objects.filter(pk="e_watch").update(visibility="invite")
        self.assertEqual(search(self.me, "wake forest").events, [])

    def test_privacy_on_bio_and_interests(self):
        # Dana's bio/interests are connections-only and Jordan isn't connected.
        self.assertEqual(search(self.me, "entrepreneurship").people, [])
        # Major stays visible (Everyone by default).
        self.assertIn("u_dana", [h.user.pk for h in search(self.me, "economics").people])

    def test_scope(self):
        res = search(self.me, "running", "clubs")
        self.assertTrue(res.clubs)
        self.assertEqual((res.events, res.listings, res.people), ([], [], []))


class SearchPageTests(CoreTestBase):
    def test_empty_query_hint(self):
        r = self.client.get("/search")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn("Try “acoustic”, “running” or “mini-fridge”.", html)
        self.assertIn('placeholder="Search Turma"', html)
        self.assertIn("autofocus", html)
        self.assertIn("Cancel", html)
        self.assertIn("max-width:760px", html)

    def test_results_page(self):
        r = self.client.get("/search?q=running")
        html = r.content.decode()
        for copy in ["BC Running Club", 'class="evrow"', "/clubs/c_run/follow", "Mateo J."]:
            self.assertIn(copy, html)
        r = self.client.get("/search?q=fridge")
        self.assertIn('class="tiles d4"', r.content.decode())
        self.assertIn("Mini-fridge", r.content.decode())

    def test_no_results(self):
        r = self.client.get("/search?q=zzzz")
        self.assertIn("No results for “zzzz”.", r.content.decode())

    def test_scope_chips(self):
        r = self.client.get("/search?q=running&scope=people")
        html = r.content.decode()
        self.assertIn('class="chip on" href="?q=running&amp;scope=people" aria-current="true">People', html)
        self.assertNotIn("BC Running Club</a>", html)
        self.assertIn('name="scope" value="people"', html)

    def test_error_state(self):
        r = self.client.get("/search?q=running&fail=1")
        self.assertIn("Couldn’t load results.", r.content.decode())
        self.client.get("/search?fail=0")


class AssetTagTests(TestCase):
    def test_css_and_js_urls_change_when_the_file_does(self):
        """Browsers cache static files; a stale turma.js once sent photo uploads to the wrong URL."""
        from django.template import Context, Template

        html = Template("{% asset 'js/turma.js' %} {% asset 'css/turma.css' %}").render(Context())
        self.assertRegex(html, r"^/static/js/turma\.js\?v=\d+ /static/css/turma\.css\?v=\d+$")
        self.assertRegex(self.client.get("/welcome").content.decode(), r'src="/static/js/turma\.js\?v=\d+"')
