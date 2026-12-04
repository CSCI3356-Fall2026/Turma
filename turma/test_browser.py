"""Browser end-to-end tests: real Chromium (Playwright) against a live Django server.

Covers what the test client can't: the JavaScript in static/js (ajax forms, optimistic likes,
tabs, overlays, confirm sheets, chat sending) and console errors on every main page.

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
from feed.models import Post, PostComment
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
        for path in ("/", "/events", "/events/discover", "/clubs", "/clubs/c_run", "/messages", "/messages/t_mateo",
                     "/connections", "/profile", "/settings", "/events/e_tempo_run", "/u/u_mateo"):
            with self.subTest(path=path):
                response = self.page.goto(self.live_server_url + path)
                self.assertEqual(response.status, 200)
        self.assertEqual(self.errors, [])

    def test_signed_out_lands_on_welcome(self):
        self.ctx.clear_cookies()
        self.go("/clubs")
        self.assertIn("/welcome", self.page.url)


class HomeFeedTests(BrowserTestCase):
    def test_like_updates_instantly_and_saves(self):
        self.go("/")
        like = self.page.locator("#d-post-p_mateo button[aria-label=Like]")
        before = int(like.locator("b").inner_text())
        like.click()
        expect(like).to_have_attribute("aria-pressed", "true")
        expect(like.locator("b")).to_have_text(str(before + 1))
        self.wait_for(lambda: Post.objects.get(pk="p_mateo").liked_by.filter(pk="u_jordan").exists(), "like saved")
        like.click()
        expect(like).to_have_attribute("aria-pressed", "false")
        self.wait_for(lambda: not Post.objects.get(pk="p_mateo").liked_by.exists(), "unlike saved")

    def test_comment_appends_without_reload(self):
        self.go("/")
        self.page.locator("#d-post-p_mateo [data-toggle='d-cmts-p_mateo']").click()
        box = self.page.locator("#d-cmts-p_mateo")
        expect(box).to_be_visible()
        box.locator("input[name=text]").fill("See you at 7")
        box.locator("button[aria-label='Send comment']").click()
        expect(box.get_by_text("See you at 7")).to_be_visible()
        expect(box.locator("input[name=text]")).to_have_value("")  # data-reset
        expect(self.page.locator("#d-post-p_mateo .cmt-count-p_mateo")).to_have_text("2")
        self.assertTrue(PostComment.objects.filter(author=self.jordan, text="See you at 7").exists())

    def test_compose_shows_error_then_posts(self):
        self.go("/")
        self.page.locator(".composer button[data-open='d-newpost']").click()
        modal = self.page.locator("#d-newpost")
        expect(modal).to_be_visible()
        modal.get_by_role("button", name="Post", exact=True).click()
        expect(modal.get_by_text("Write something or paste a link.")).to_be_visible()
        modal.locator("#d-post-body").fill("Browser-made post")
        modal.get_by_role("button", name="Post", exact=True).click()
        expect(self.page.locator("#d-feed-all").get_by_text("Browser-made post")).to_be_visible()
        self.assertTrue(Post.objects.filter(author_user=self.jordan, body="Browser-made post").exists())

    def test_tabs_switch_panels(self):
        self.go("/")
        self.page.locator("[data-home-tabs] [data-tab='d-feed-friends']").first.click()
        expect(self.page.locator("#d-feed-friends")).to_be_visible()
        expect(self.page.locator("#d-feed-all")).to_be_hidden()


class EventTests(BrowserTestCase):
    def test_rsvp_then_cancel_through_confirm(self):
        ev = make(User.objects.get(pk="u_maya"), title="Browser RSVP night", capacity=10)
        self.go("/events/discover")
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


class MessagingTests(BrowserTestCase):
    def test_send_message_appears_in_chat(self):
        self.go("/messages/t_mateo")
        self.page.locator("#d-msg-input").fill("On my way!")
        self.page.locator("form[data-list='d-bubbles'] button[type=submit]").click()
        expect(self.page.locator("#d-bubbles").get_by_text("On my way!")).to_be_visible()
        expect(self.page.locator("#d-msg-input")).to_have_value("")
        self.wait_for(lambda: Message.objects.filter(thread_id="t_mateo", sender=self.jordan, text="On my way!").exists(),
                      "message saved")
