from django.test import TestCase
from django.urls import reverse

from .models import Club, Event, Listing, Post, Student


class TurmaPagesTest(TestCase):
    """The demo data migration runs before tests, so every page has content."""

    def setUp(self):
        self.me = Student.objects.get(is_current=True)

    def test_pages_load_without_javascript(self):
        event, club, listing = Event.objects.first(), Club.objects.first(), Listing.objects.first()
        urls = [reverse(n) for n in ["home", "events", "events-all", "calendar", "clubs", "market",
                                     "market-saved", "messages", "connections", "profile", "settings",
                                     "post-create", "event-create", "club-create", "listing-create",
                                     "onboarding-start"]]
        urls += [event.get_absolute_url(), club.get_absolute_url(), listing.get_absolute_url()]
        for url in urls:
            response = self.client.get(url, follow=True)
            self.assertEqual(response.status_code, 200, url)
            self.assertNotContains(response, "<script", msg_prefix=url)

    def test_like_and_rsvp(self):
        post, event = Post.objects.first(), Event.objects.last()
        self.client.post(reverse("post-like", args=[post.pk]))
        self.client.post(reverse("event-rsvp", args=[event.pk]))
        self.assertTrue(post.likes.filter(pk=self.me.pk).exists())
        self.assertTrue(event.attendees.filter(pk=self.me.pk).exists())

    def test_create_post(self):
        self.client.post(reverse("post-create"), {"content": "Hello BC"})
        self.assertTrue(Post.objects.filter(content="Hello BC", author=self.me).exists())
