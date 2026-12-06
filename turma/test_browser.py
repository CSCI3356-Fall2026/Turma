"""Browser end-to-end tests: real Chromium (Playwright) against a live Django server.

Covers what the test client can't: the JavaScript in static/js (ajax forms, confirm sheets,
the marketplace save toggle, chat sending) and console errors on every main page.

Setup (once):  .venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m playwright install chromium
Run:           .venv/bin/python manage.py test turma.test_browser
Watch it:      HEADED=1 .venv/bin/python manage.py test turma.test_browser
Skipped automatically when Playwright isn't installed.
"""

import os
import unittest

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.management import call_command
from django.db import OperationalError
from django.test import Client

from accounts.models import User
from clubs.models import Membership
from core import clock
from events.models import RSVP
from events.tests import make
from market.models import Listing, SavedListing
from messaging.models import Message

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

# Playwright's sync API runs an event loop in this thread; Django's ORM refuses that unless told otherwise.
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")


@unittest.skipIf(sync_playwright is None, "Playwright not installed (pip install -r requirements-dev.txt)")
class BrowserTestCase(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(headless=not os.environ.get("HEADED"))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        super().tearDownClass()

    def setUp(self):
        clock.reset()
        call_command("seed", verbosity=0)
        self.jordan = User.objects.get(pk="u_jordan")
        self.ctx = self.browser.new_context(viewport={"width": 1280, "height": 900})
        self.ctx.set_default_timeout(5000)
        self.page = self.ctx.new_page()
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.sign_in(self.jordan)

    def tearDown(self):
        self.ctx.close()
        clock.reset()
        self.assertEqual(self.errors, [], "JavaScript errors on the page")

    def sign_in(self, user):
        c = Client()
        c.force_login(user)
        self.ctx.clear_cookies()
        self.ctx.add_cookies([{"name": "sessionid", "value": c.cookies["sessionid"].value, "url": self.live_server_url}])

    def go(self, path):
        self.page.goto(self.live_server_url + path)

    def wait_for(self, check, msg="condition"):
        """Poll the database until an ajax request has landed."""
        for _ in range(50):
            try:
                if check():
                    return
            except OperationalError:  # in-memory SQLite is shared with the live server; retry if it's busy
                pass
            self.page.wait_for_timeout(100)
        self.fail(f"Timed out waiting for {msg}")


class PageLoadTests(BrowserTestCase):
    def test_main_pages_load_without_js_errors(self):
        for path in ("/", "/events", "/calendar", "/market", "/clubs", "/clubs/c_run", "/messages", "/messages/t_mateo",
                     "/connections", "/profile", "/settings", "/events/e_tempo_run", "/u/u_mateo"):
            with self.subTest(path=path):
                response = self.page.goto(self.live_server_url + path)
                self.assertEqual(response.status, 200)
        self.assertEqual(self.errors, [])

    def test_wide_pages_use_the_available_space(self):
        for number in range(3):
            event = make(User.objects.get(pk="u_maya"), title=f"Layout event {number}")
            RSVP.objects.create(event=event, user=self.jordan)
            Listing.objects.create(
                seller=self.jordan, title=f"Layout listing {number}", description="For the layout test",
                price=5, category="Textbooks", meetup_spot="O'Neill Library",
            )
        pages = {
            "/": ".ev-grid:has(.ev-card)", "/events": ".ev-grid",
            "/clubs": ".club-list", "/market": ".mk-grid",
        }
        details = ("/settings", "/connections", "/messages", "/profile", "/clubs/c_run", "/events/e_tempo_run")
        for width in (960, 1024, 1280, 1440, 1920):
            self.page.set_viewport_size({"width": width, "height": 900})
            for path in (*pages, *details):
                with self.subTest(width=width, path=path):
                    self.go(path)
                    body = self.page.locator(".d-shell > .dbody").bounding_box()
                    self.assertLess(width - body["x"] - body["width"], width / 10)
                    self.assertLessEqual(self.page.locator("html").evaluate("el => el.scrollWidth"), width)
                    if width >= 1440 and path in pages:
                        grid = self.page.locator(f".d-shell {pages[path]}").first
                        first, second = [grid.locator(":scope > *").nth(i).bounding_box() for i in (0, 1)]
                        self.assertGreater(second["x"], first["x"])
                        self.assertAlmostEqual(second["y"], first["y"], delta=1)

    def test_events_empty_state_and_mobile_list(self):
        self.page.set_viewport_size({"width": 1440, "height": 900})
        self.go("/events?tab=waitlist")
        empty = self.page.locator(".d-shell .ev-empty")
        expect(empty.get_by_role("link", name="Browse events")).to_have_attribute("href", "/")
        self.assertGreaterEqual(empty.bounding_box()["height"], 280)

        self.page.set_viewport_size({"width": 390, "height": 844})
        self.go("/")
        expect(self.page.locator(".d-shell")).to_be_hidden()
        expect(self.page.locator(".m-shell .ev-card").first).to_be_visible()
        self.assertLessEqual(self.page.locator("html").evaluate("el => el.scrollWidth"), 390)

    def test_signed_out_lands_on_welcome(self):
        self.ctx.clear_cookies()
        self.go("/clubs")
        self.assertIn("/welcome", self.page.url)


class EventTests(BrowserTestCase):
    def test_rsvp_then_cancel_through_confirm(self):
        ev = make(User.objects.get(pk="u_maya"), title="Browser RSVP night", capacity=10)
        self.go("/")
        card = self.page.locator(f"#d-ev-{ev.pk}")
        card.get_by_role("button", name="RSVP to Browser RSVP night").click()
        self.wait_for(lambda: RSVP.objects.filter(event=ev, user=self.jordan).exists(), "RSVP saved")
        going = card.get_by_role("button", name="You’re going to Browser RSVP night. Cancel RSVP")
        expect(going).to_be_visible()
        going.click()
        confirm = self.page.locator("#d-ev-cancel")
        expect(confirm).to_be_visible()  # cancelling asks first
        confirm.locator("[data-confirm-go]").click()
        self.wait_for(lambda: not RSVP.objects.filter(event=ev, user=self.jordan).exists(), "RSVP cancelled")
        expect(card.get_by_role("button", name="RSVP to Browser RSVP night")).to_be_visible()


class ClubTests(BrowserTestCase):
    def test_join_open_club(self):
        self.go("/clubs/c_chess")
        self.page.locator("form[action='/clubs/c_chess/join'] button:visible").click()
        self.wait_for(lambda: Membership.objects.filter(club_id="c_chess", user=self.jordan).exists(), "membership")


class MarketplaceTests(BrowserTestCase):
    def test_save_toggles_in_place(self):
        listing = Listing.objects.exclude(seller=self.jordan).filter(sold_at__isnull=True).first()
        self.go(f"/market/{listing.pk}")
        save = self.page.locator(f"form[data-id='{listing.pk}'] button:visible")
        # Wait for each response before reading the DB: the live server shares the in-memory SQLite
        # connection with this thread, so polling mid-request can make the server's write fail.
        with self.page.expect_response(lambda r: r.url.endswith(f"/market/{listing.pk}/save")) as resp:
            save.click()
        self.assertTrue(resp.value.ok, f"save returned {resp.value.status}")
        expect(save).to_have_attribute("aria-pressed", "true")
        self.assertTrue(SavedListing.objects.filter(listing=listing, user=self.jordan).exists())
        with self.page.expect_response(lambda r: r.url.endswith(f"/market/{listing.pk}/unsave")) as resp:
            save.click()
        self.assertTrue(resp.value.ok, f"unsave returned {resp.value.status}")
        expect(save).to_have_attribute("aria-pressed", "false")
        self.assertFalse(SavedListing.objects.filter(listing=listing, user=self.jordan).exists())


class MessagingTests(BrowserTestCase):
    def test_send_message_appears_in_chat(self):
        self.go("/messages/t_mateo")
        self.page.locator("#d-msg-input").fill("On my way!")
        self.page.locator("form[data-list='d-bubbles'] button[type=submit]").click()
        expect(self.page.locator("#d-bubbles").get_by_text("On my way!")).to_be_visible()
        expect(self.page.locator("#d-msg-input")).to_have_value("")
        self.wait_for(lambda: Message.objects.filter(thread_id="t_mateo", sender=self.jordan, text="On my way!").exists(),
                      "message saved")
