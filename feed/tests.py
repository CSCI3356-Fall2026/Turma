"""Home and New post (spec §11.2–11.3)."""

from django.core.management import call_command
from django.test import TestCase

from accounts.models import User
from core import clock
from feed.models import Post

FETCH = {"HTTP_X_REQUESTED_WITH": "fetch"}


class FeedTestBase(TestCase):
    def setUp(self):
        clock.reset()
        call_command("seed", verbosity=0)
        self.me = User.objects.get(pk="u_jordan")
        self.client.force_login(self.me)


class HomeTests(FeedTestBase):
    def test_home_renders_both_layouts(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        for copy in ['data-open="m-notifs"', '<span class="bell-count" aria-hidden="true">1</span>', "Good evening, Jordan",
                     "Share something with BC…", "Computer Science major · Running, Music, Coding",
                     'id="d-newpost"', "Find your people"]:
            self.assertIn(copy, html)
        self.assertNotIn("data-open-on-load", html)
        self.assertIn('href="/clubs"', html)  # Clubs is back in the navigation
        for retired in ['href="/search', 'href="/market', 'href="/events', "Happening tonight"]:
            self.assertNotIn(retired, html)


    def test_tabs_and_panels(self):
        peer = User.objects.get(pk="u_kai")
        peer.interests = ["Running"]
        peer.save()
        suggested_post = Post.objects.create(author_user=peer, body="Run together?", interest_tags=["Running"])
        r = self.client.get("/?tab=friends")
        html = r.content.decode()
        self.assertIn('id="m-feed-all" role="tabpanel" class="stack" hidden><template data-parked>', html)
        self.assertNotIn('id="m-feed-friends" role="tabpanel" class="stack" hidden', html)
        friends = [c.post.pk for c in r.context["posts_friends"]]
        self.assertIn("p_mateo", friends)
        self.assertNotIn(suggested_post.pk, friends)
        self.assertIn(suggested_post.pk, [c.post.pk for c in r.context["posts_suggested"]])

    def test_filters_persist_in_session_and_apply(self):
        r = self.client.get("/?f=1&interest=Music&interest=Coding&tab=suggested")
        self.assertRedirects(r, "/?tab=suggested", fetch_redirect_response=False)
        r = self.client.get("/")
        self.assertIn("Music · Coding active", r.content.decode())
        self.assertTrue(r.context["posts_all"])
        self.assertTrue(all(set(c.post.interest_tags) & {"Music", "Coding"} for c in r.context["posts_all"]))
        self.client.get("/?f=1")
        r = self.client.get("/")
        self.assertFalse(r.context["filters"].active)
        self.assertNotIn(" active</span>", r.content.decode())

    def test_compose_param_opens_modal(self):
        html = self.client.get("/?compose=1").content.decode()
        self.assertIn('id="d-newpost" hidden data-open-on-load', html)
        self.assertIn('name="body"', html)

    def test_error_state(self):
        r = self.client.get("/?fail=1")
        html = r.content.decode()
        self.assertIn("Couldn’t load your feed. Check your connection.", html)
        self.assertIn("btn sec block", html)
        self.client.get("/?fail=0")

    def test_empty_feed(self):
        from accounts.models import Connection

        Post.objects.all().delete()
        Connection.objects.all().delete()
        r = self.client.get("/")
        self.assertIn("Nothing here yet", r.content.decode())
        self.assertIn("Connect with people to fill this tab.", r.content.decode())


class NewPostTests(FeedTestBase):
    def test_page_renders(self):
        r = self.client.get("/post/new")
        html = r.content.decode()
        self.assertEqual(r.status_code, 200)
        for copy in ["New post", "Discard this post?", "Jordan (you)", 'name="body"', 'name="link"']:
            self.assertIn(copy, html)
        self.assertNotIn('class="tabbar"', html)
        self.assertNotIn('name="club_tags"', html)

    def test_validation_errors_inline(self):
        r = self.client.post("/post/new", {"src": "page", "body": "", "link": "nope"}, **FETCH)
        data = r.json()
        self.assertTrue(data["ok"])
        html = data["replace"]["#m-post-form"]
        self.assertIn("That doesn’t look like a link.", html)
        r = self.client.post("/post/new", {"src": "home", "body": ""}, **FETCH)
        self.assertIn("Write something or paste a link.", r.json()["replace"]["#d-post-form"])
        # without JS the page re-renders with errors
        r = self.client.post("/post/new", {"src": "page", "body": ""})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Write something or paste a link.", r.content.decode())
        r = self.client.post("/post/new", {"src": "home", "body": ""})
        self.assertIn('id="d-newpost" hidden data-open-on-load', r.content.decode())

    def test_create_post_shows_first_on_home(self):
        r = self.client.post("/post/new", {"src": "page", "body": "Hello BC", "tags": ["Running"]}, **FETCH)
        self.assertEqual(r.json()["redirect"], "/")
        r = self.client.get("/")
        self.assertEqual(r.context["posts_all"][0].post.body, "Hello BC")
        self.assertIn("Posted to BC", r.content.decode())
