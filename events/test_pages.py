"""Events frontend: the /events list, the event cards and the /events/<id> page."""

from events.models import RSVP
from events.tests import EventTestBase, make, student
from events.views import blurb


class BlurbTests(EventTestBase):
    def test_cuts_after_the_first_sentence(self):
        self.assertEqual(blurb("Free coffee. Bring a friend."), ("Free coffee…", True))

    def test_long_first_sentence_is_cut_on_a_word(self):
        text, cut = blurb("word " * 40 + "end.")
        self.assertTrue(cut)
        self.assertTrue(text.endswith("word…"))
        self.assertLessEqual(len(text), 79)

    def test_short_description_is_left_alone(self):
        self.assertEqual(blurb("Just one sentence."), ("Just one sentence.", False))
        self.assertEqual(blurb(""), ("", False))


class EventPagesTests(EventTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.me)

    def test_list_shows_a_card_with_default_banner_and_links(self):
        ev = make(self.host, title="Late night study", description="Coffee and bagels. Bring notes.")
        html = self.client.get("/events").content.decode()
        self.assertIn('id="ev-%s"' % ev.pk, html)
        self.assertIn("img/landing/gasson-day.jpg", html)
        self.assertIn('href="/events/%s"' % ev.pk, html)          # title + View more
        self.assertIn('href="/u/%s"' % self.host.pk, html)        # host link
        self.assertIn("Coffee and bagels…", html)
        self.assertIn('action="/events/%s/rsvp"' % ev.pk, html)
        self.assertIn("0 going", html)

    def test_capacity_count_and_full_event_is_greyed_out(self):
        ev = make(self.host, capacity=1)
        html = self.client.get("/events").content.decode()
        self.assertIn("0/1 going", html)
        RSVP.objects.create(event=ev, user=self.friend)
        html = self.client.get("/events").content.decode()
        self.assertIn("1/1 going", html)
        self.assertIn('class="ev-btn ev-btn-off" disabled', html)
        self.assertNotIn('action="/events/%s/rsvp"' % ev.pk, html)

    def test_going_shows_cancel(self):
        ev = make(self.host)
        RSVP.objects.create(event=ev, user=self.me)
        html = self.client.get("/events").content.decode()
        self.assertIn('action="/events/%s/rsvp/cancel"' % ev.pk, html)
        self.assertIn("1 going", html)

    def test_rsvp_json_drives_the_card(self):
        ev = make(self.host, capacity=30)
        r = self.client.post(f"/events/{ev.pk}/rsvp", HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json()["state"], "going")
        self.assertEqual(r.json()["going"], 1)

    def test_event_page_and_hidden_events(self):
        ev = make(self.host, title="Open mic", location="Hillside", description="Sign up at the door.")
        r = self.client.get(f"/events/{ev.pk}")
        self.assertContains(r, "Open mic")
        self.assertContains(r, "Hillside")
        hidden = make(self.stranger, visibility="connections")
        self.assertEqual(self.client.get(f"/events/{hidden.pk}").status_code, 404)
        self.assertEqual(self.client.get("/events/new").status_code, 404)

    def test_nav_links_to_events(self):
        html = self.client.get("/events").content.decode()
        self.assertIn('href="/events" aria-current="page"', html)
