"""Home and New post (spec §11.2–11.3)."""

from django.core.management import call_command
from django.test import TestCase

from accounts.models import User
from core import clock
from events.models import Event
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
        # mobile header + greeting
        self.assertIn("Search Turma", html)
        self.assertIn('data-open="m-notifs"', html)
        self.assertIn("dot bell-dot", html)
        self.assertIn("Good evening, Jordan", html)
        self.assertIn("Computer Science ’29 · 2 things tonight", html)
        # tonight strip (mobile) + happening tonight (desktop)
        self.assertIn("Acoustic Night at The Rat", html)
        self.assertIn("Happening tonight", html)
        self.assertIn('aria-label="RSVP to Mod social · sophomores"', html)
        # posts, market row, seasonal banner
        self.assertIn("Club · 98 members · officer post", html)
        self.assertIn("Near you in Market", html)
        self.assertIn("Welcome Week", html)
        # desktop rails + composer
        self.assertIn("Share something with BC…", html)
        self.assertIn("Computer Science major · Running, Music, Coding", html)
        self.assertNotIn("CS major", html)
        self.assertIn("Trending at BC", html)
        self.assertIn("Market near you", html)
        self.assertIn('id="d-newpost"', html)
        self.assertNotIn("data-open-on-load", html)

    def test_market_row_excludes_own_and_sold(self):
        r = self.client.get("/")
        listings = [x["item"].pk for x in r.context["listings"]]
        self.assertEqual(len(listings), 2)
        self.assertNotIn("l_textbook", listings)  # Jordan's own
        self.assertEqual(listings, ["l_fridge", "l_tickets"])

    def test_tabs_and_panels(self):
        r = self.client.get("/?tab=friends")
        html = r.content.decode()
        self.assertIn("Only people and clubs you follow show up here.", html)
        self.assertIn("You follow this club · ", html)
        self.assertIn("Matched on Running, Music and Coding — clubs and posts you don’t follow yet.", html)
        self.assertIn("Matched on Running, Music and Coding.", html)
        # inactive panels are parked
        self.assertIn('id="m-feed-all" role="tabpanel" class="stack" hidden><template data-parked>', html)
        self.assertNotIn('id="m-feed-friends" role="tabpanel" class="stack" hidden', html)
        friends = [c.post.pk for c in r.context["posts_friends"]]
        self.assertIn("p_mateo", friends)
        suggested = [c.post.pk for c in r.context["posts_suggested"]]
        self.assertIn("p_music", suggested)

    def test_filters_persist_in_session_and_apply(self):
        r = self.client.get("/?f=1&when=tonight&interest=Music&interest=Coding&tab=suggested")
        self.assertRedirects(r, "/?tab=suggested", fetch_redirect_response=False)
        r = self.client.get("/")
        self.assertIn("Tonight · Music · Coding active", r.content.decode())
        self.assertTrue(all(set(c.post.interest_tags) & {"Music", "Coding"} for c in r.context["posts_all"]))
        # Free filter keeps only free events in the strip
        Event.objects.filter(pk="e_modsocial").update(price=5)
        self.client.get("/?f=1&free=1")
        r = self.client.get("/")
        titles = [fl.ev.pk for fl in r.context["flyers"]]
        self.assertNotIn("e_modsocial", titles)
        self.assertIn("e_acoustic", titles)
        self.assertIn("Free active", r.content.decode())
        # clearing
        self.client.get("/?f=1")
        r = self.client.get("/")
        self.assertFalse(r.context["filters"].active)
        self.assertNotIn(" active</span>", r.content.decode())

    def test_compose_param_opens_modal_with_club_preset(self):
        r = self.client.get("/?compose=1&club=c_run")
        html = r.content.decode()
        self.assertIn('id="d-newpost" hidden data-open-on-load', html)
        self.assertEqual(r.context["compose"]["as"], "c_run")
        self.assertEqual(r.context["compose"]["club_tags"], ["c_run"])

    def test_error_state(self):
        r = self.client.get("/?fail=1")
        html = r.content.decode()
        self.assertIn("Couldn’t load your feed. Check your connection.", html)
        self.assertIn("btn sec block", html)
        self.client.get("/?fail=0")

    def test_empty_feed(self):
        from accounts.models import Connection

        Post.objects.all().delete()
        self.me.memberships.all().delete()
        Connection.objects.all().delete()
        r = self.client.get("/")
        self.assertIn("Nothing here yet", r.content.decode())
        self.assertIn("Connect with people or follow clubs to fill this tab.", r.content.decode())

    def test_tonight_empty(self):
        Event.objects.filter(start__date__lte="2025-10-18").delete()
        r = self.client.get("/")
        html = r.content.decode()
        self.assertIn("Nothing on tonight yet.", html)
        self.assertIn("See this week →", html)

    def test_rsvp_from_home_strip_toast(self):
        r = self.client.post("/events/e_modsocial/rsvp", {"style": "flyer", "uid": "m", "home": "1"}, **FETCH)
        self.assertEqual(r.json()["toast"], "You’re in! Added to your calendar")


class NewPostTests(FeedTestBase):
    def test_page_renders(self):
        r = self.client.get("/post/new?club=c_run")
        html = r.content.decode()
        self.assertEqual(r.status_code, 200)
        self.assertIn("New post", html)
        self.assertIn("Discard this post?", html)
        self.assertIn("Jordan (you)", html)
        self.assertIn("Running Club", html)
        self.assertIn("Pick a date and time…", html)
        self.assertIn("Other location…", html)
        self.assertNotIn('class="tabbar"', html)
        self.assertEqual(r.context["form"]["as"], "c_run")

    def test_validation_errors_inline(self):
        r = self.client.post("/post/new", {"src": "page", "body": "", "link": "nope"}, **FETCH)
        data = r.json()
        self.assertTrue(data["ok"])
        html = data["replace"]["#m-post-form"]
        self.assertIn("That doesn’t look like a link.", html)
        r = self.client.post("/post/new", {"src": "home", "body": ""}, **FETCH)
        self.assertIn("Write something or paste a link.", r.json()["replace"]["#d-post-form"])
        r = self.client.post("/post/new", {"src": "page", "body": "Run?", "title": "Reservoir run", "capacity": "x"}, **FETCH)
        html = r.json()["replace"]["#m-post-form"]
        self.assertIn("Pick when it’s happening.", html)
        self.assertIn("Pick where it’s happening.", html)
        self.assertIn("Enter a whole number, or leave it blank for no limit.", html)
        # without JS the page re-renders with errors
        r = self.client.post("/post/new", {"src": "page", "body": ""})
        self.assertEqual(r.status_code, 200)
        self.assertIn("Write something or paste a link.", r.content.decode())
        r = self.client.post("/post/new", {"src": "home", "body": ""})
        self.assertIn('id="d-newpost" hidden data-open-on-load', r.content.decode())

    def test_create_post_shows_first_on_home(self):
        r = self.client.post("/post/new", {"src": "page", "body": "Hello BC", "tags": ["Running"]}, **FETCH)
        self.assertEqual(r.json()["redirect"], "/")
        r = self.client.get("/")
        self.assertEqual(r.context["posts_all"][0].post.body, "Hello BC")
        self.assertIn("Posted to BC", r.content.decode())

    def test_create_post_as_club_with_event(self):
        r = self.client.post("/post/new", {
            "src": "home", "as": "c_run", "body": "Join us", "title": "Reservoir run", "when": "sat",
            "where": "other", "where_other": "Mods gate", "capacity": "10", "club_tags": ["c_run"],
        })
        self.assertRedirects(r, "/", fetch_redirect_response=False)
        post = Post.objects.get(body="Join us")
        self.assertEqual(post.author_club_id, "c_run")
        self.assertTrue(post.officer_post)
        self.assertEqual(post.event.place, "Mods gate")
        self.assertEqual(post.event.capacity, 10)
        self.assertEqual(post.event.start.weekday(), 5)

    def test_custom_when(self):
        self.client.post("/post/new", {"src": "page", "body": "x", "title": "T", "when": "custom",
                                       "when_at": "2025-10-30T18:30", "where": "The Rat"})
        ev = Post.objects.get(body="x").event
        self.assertEqual((ev.start.month, ev.start.day), (10, 30))

    def test_cannot_post_as_other_club(self):
        r = self.client.post("/post/new", {"src": "page", "as": "c_music", "body": "hi"}, **FETCH)
        self.assertFalse(r.json()["ok"])
        self.assertEqual(r.json()["error"], "You can only post as clubs you run.")
