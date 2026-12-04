"""Home: the feed of upcoming events (student posts were retired from the interface)."""

from django.core.management import call_command
from django.test import TestCase
from django.urls import Resolver404, resolve

from accounts.models import User
from accounts.services import connected_ids
from core import clock
from events.models import RSVP, Event


class FeedTestBase(TestCase):
    def setUp(self):
        clock.reset()
        call_command("seed", verbosity=0)
        self.me = User.objects.get(pk="u_jordan")
        self.client.force_login(self.me)


class HomeTests(FeedTestBase):
    def test_search_and_price_filter_event_board(self):
        from decimal import Decimal

        event = Event.objects.filter(end__gt=clock.now()).first()
        event.title = "Unique test concert"
        event.price = Decimal("5.00")
        event.save()
        response = self.client.get("/", {"q": "Unique test", "price": "paid"})
        self.assertContains(response, "Unique test concert")
        self.assertContains(response, 'name="q"')
        self.assertNotContains(self.client.get("/", {"q": "Unique test", "price": "free"}), "Unique test concert")

    def test_home_shows_event_cards_not_posts(self):
        html = self.client.get("/").content.decode()
        self.assertIn("Good evening, Jordan", html)
        upcoming = Event.objects.filter(end__gt=clock.now())
        self.assertTrue(upcoming.exists())
        for ev in upcoming:
            self.assertIn(f'id="d-ev-{ev.pk}"', html)
        for ev in Event.objects.filter(end__lte=clock.now()):  # ended events stay off Home
            self.assertNotIn(f'id="d-ev-{ev.pk}"', html)
        for gone in ["Share something with BC…", 'action="/post/new"', "post-card"]:
            self.assertNotIn(gone, html)
        self.assertIn('href="/clubs"', html)  # Clubs is live in the nav (from main)
        self.assertIn('href="/events"', html)  # My Events

    def test_tabs(self):
        html = self.client.get("/").content.decode()
        for href in ['href="/" class="on" aria-current="page"', 'href="/?tab=for_you"', 'href="/?tab=friends"']:
            self.assertIn(href, html)

    def test_for_you_matches_my_interests(self):
        self.me.interests = ["Board Games"]
        self.me.save()
        html = self.client.get("/?tab=for_you").content.decode()
        self.assertIn("Board game night", html)
        self.assertNotIn("Mini hackathon", html)

    def test_friends_tab_shows_what_connections_go_to(self):
        friend = next(iter(connected_ids(self.me)))
        Event.objects.filter(created_by_id=friend).delete()
        RSVP.objects.filter(user_id=friend).delete()
        ev = Event.objects.filter(end__gt=clock.now()).exclude(created_by=self.me).first()
        RSVP.objects.create(event=ev, user_id=friend)
        self.assertIn(f'id="d-ev-{ev.pk}"', self.client.get("/?tab=friends").content.decode())

    def test_empty_state_offers_create(self):
        Event.objects.all().delete()
        html = self.client.get("/").content.decode()
        self.assertIn("No upcoming events yet", html)
        self.assertIn('href="/events/new" data-ev-overlay', html)

    def test_post_routes_are_gone(self):
        for path in ("/post/new", "/posts/p_mateo/like", "/posts/p_mateo/comment"):
            with self.subTest(path=path), self.assertRaises(Resolver404):
                resolve(path)
