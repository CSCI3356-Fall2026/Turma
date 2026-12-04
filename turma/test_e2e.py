"""End-to-end tests across every app, through the full Django stack (URLs, middleware, views,
templates, database). No browser: JavaScript is covered by tests/js and every action also works
as a plain form post, so the test client exercises the same flows a student clicks through.

Run: .venv/bin/python manage.py test turma.test_e2e
"""

from django.core.management import call_command
from django.test import TestCase

from accounts.models import Notification, User
from accounts.testing import google_sign_in
from clubs.models import Club
from core import clock
from events.models import RSVP, Event
from events.tests import form as event_form
from feed.models import Post
from messaging.models import Message, Thread

FETCH = {"HTTP_X_REQUESTED_WITH": "fetch"}

PAGES = [
    "/", "/?tab=friends", "/?tab=suggested", "/post/new",
    "/events", "/events/discover", "/events/discover?tab=for_you", "/events/discover?tab=friends", "/events/new",
    "/clubs", "/clubs/new", "/messages", "/messages?new=1", "/connections",
    "/profile", "/profile/edit", "/settings", "/settings/privacy", "/settings/verification",
    "/settings/blocked", "/settings/safety", "/credits",
]


class SeededE2E(TestCase):
    def setUp(self):
        clock.reset()
        call_command("seed", verbosity=0)
        self.jordan = User.objects.get(pk="u_jordan")

    def tearDown(self):
        clock.reset()

    def as_user(self, user):
        self.client.force_login(user)
        return user


class SignedOutTests(SeededE2E):
    def test_every_app_page_redirects_to_welcome(self):
        for path in PAGES[:-1] + ["/u/u_mateo", "/clubs/c_run", "/events/e_tempo_run", "/messages/t_mateo"]:
            with self.subTest(path=path):
                r = self.client.get(path)
                self.assertEqual(r.status_code, 302)
                self.assertTrue(r["Location"].startswith("/welcome?next="))

    def test_public_pages_render(self):
        for path in ("/welcome", "/credits"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_actions_refuse_signed_out(self):
        for path in ("/post/new", "/posts/p_mateo/like", "/events/create", "/clubs/c_run/join", "/people/u_mateo/dm"):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path).status_code, 302)
        self.assertFalse(Post.objects.exclude(pk__in=["p_mateo", "p_amara"]).exists())


class SmokeCrawlTests(SeededE2E):
    """Every page, and every seeded object's page, renders for a signed-in student."""

    def dynamic_pages(self):
        return ([f"/u/{u.pk}" for u in User.objects.filter(is_superuser=False).exclude(pk=self.jordan.pk)]
                + [f"/clubs/{c.pk}" for c in Club.objects.all()]
                + [f"/events/{e.pk}" for e in Event.objects.all()]
                + [f"/messages/{t.pk}" for t in Thread.objects.filter(participants=self.jordan)])

    def test_all_pages_render(self):
        self.as_user(self.jordan)
        for path in PAGES + self.dynamic_pages():
            with self.subTest(path=path):
                self.assertIn(self.client.get(path).status_code, (200, 404))  # 404 = hidden by privacy, never 500

    def test_static_pages_are_200(self):
        self.as_user(self.jordan)
        for path in PAGES:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_officer_pages(self):
        self.as_user(self.jordan)  # president of c_code, officer of c_run
        for path in ("/clubs/c_code/manage", "/clubs/c_code/edit", "/clubs/c_code/chat", "/clubs/c_run/manage"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)
        self.assertEqual(self.client.get("/clubs/c_wics/manage").status_code, 404)  # not an officer

    def test_pages_survive_fail_mode(self):
        self.as_user(self.jordan)
        self.client.get("/?fail=1")
        for path in PAGES + self.dynamic_pages():
            with self.subTest(path=path):
                self.assertIn(self.client.get(path).status_code, (200, 404))
        self.client.get("/?fail=0")

    def test_unknown_url_is_branded_404(self):
        self.as_user(self.jordan)
        self.assertEqual(self.client.get("/definitely/not/here").status_code, 404)

    def test_onboarded_user_skips_welcome_and_onboarding(self):
        self.as_user(self.jordan)
        self.assertRedirects(self.client.get("/welcome"), "/", fetch_redirect_response=False)
        self.assertRedirects(self.client.get("/onboarding/interests"), "/", fetch_redirect_response=False)


class NewStudentJourneyTests(SeededE2E):
    """A brand-new student signs in, onboards, connects, chats, joins a club, RSVPs and posts."""

    def test_full_journey(self):
        c = self.client

        # 1. Sign in with Google → onboarding is enforced.
        r = google_sign_in(c, "riley.nguyen@bc.edu", name="Riley Nguyen")
        self.assertRedirects(r, "/onboarding/year-major", fetch_redirect_response=False)
        self.assertRedirects(c.get("/clubs"), "/onboarding/year-major", fetch_redirect_response=False)
        riley = User.objects.get(email="riley.nguyen@bc.edu")

        # 2. Onboarding.
        self.assertContains(c.post("/onboarding/year-major", {"class_year": "2028", "major": "Nope"}), "Choose a major.",
                            status_code=400)
        r = c.post("/onboarding/year-major", {"class_year": "2028", "major": "Computer Science"})
        self.assertRedirects(r, "/onboarding/interests", fetch_redirect_response=False)
        r = c.post("/onboarding/interests", {"interests": ["Coding", "Running", "Music"]})
        self.assertRedirects(r, "/onboarding/people", fetch_redirect_response=False)
        self.assertEqual(c.get("/onboarding/people").status_code, 200)
        self.assertRedirects(c.post("/onboarding/done"), "/", fetch_redirect_response=False)
        riley.refresh_from_db()
        self.assertFalse(riley.needs_onboarding)
        self.assertTrue(riley.onboarding_complete)
        self.assertContains(c.get("/"), "Share something with BC")

        # 3. Connect with Jordan; Jordan is notified and accepts.
        self.assertEqual(c.post("/people/u_jordan/connect", **FETCH).json()["state"], "sent")
        self.assertEqual(c.post("/people/u_jordan/dm", **FETCH).status_code, 400)  # not connected yet
        self.assertTrue(Notification.objects.filter(user=self.jordan, actor=riley).exists())
        self.as_user(self.jordan)
        self.assertContains(c.get("/connections"), "Riley")
        self.assertEqual(c.post(f"/people/{riley.pk}/accept", **FETCH).status_code, 200)

        # 4. Riley messages Jordan; Jordan sees it.
        self.as_user(riley)
        r = c.post("/people/u_jordan/dm", **FETCH).json()
        thread_url = r["redirect"]
        self.assertEqual(c.post(f"{thread_url}/send", {"text": "Hey! Running club tomorrow?"}, **FETCH).status_code, 200)
        self.as_user(self.jordan)
        self.assertContains(c.get("/messages"), "Hey! Running club tomorrow?")
        self.assertContains(c.get(thread_url), "Hey! Running club tomorrow?")

        # 5. Riley joins an open club and requests a request-only club; Jordan (president) approves.
        self.as_user(riley)
        self.assertEqual(c.post("/clubs/c_run/join", **FETCH).json()["state"], "joined")
        self.assertEqual(c.post("/clubs/c_code/join", **FETCH).json()["state"], "requested")
        self.as_user(self.jordan)
        req = Club.objects.get(pk="c_code").join_requests.get(user=riley)
        self.assertEqual(c.post(f"/clubs/c_code/requests/{req.pk}/approve", **FETCH).status_code, 200)
        self.assertEqual(c.post("/clubs/c_code/announcements", {"text": "Build night moved to Wed."}, **FETCH).status_code, 200)

        # 6. Jordan hosts a members-only Eagle Coders event; Riley (now a member) sees it and RSVPs.
        r = c.post("/events/create", event_form(title="Hack night", host="c_code", visibility="members"), **FETCH)
        self.assertEqual(r.status_code, 200, r.content)
        event_id = r.json()["event_id"]
        self.as_user(riley)
        self.assertContains(c.get("/clubs/c_code"), "Build night moved to Wed.")
        self.assertContains(c.get(f"/events/{event_id}"), "Hack night")
        self.assertEqual(c.post(f"/events/{event_id}/rsvp", **FETCH).json()["state"], "going")
        self.assertTrue(RSVP.objects.filter(event_id=event_id, user=riley).exists())
        self.assertContains(c.get("/events"), "Hack night")

        # 7. Riley posts; Jordan (a connection) sees it, likes and comments.
        self.assertRedirects(c.post("/post/new", {"body": "First post from Riley", "tags": ["Coding"]}), "/",
                             fetch_redirect_response=False)
        post = Post.objects.get(author_user=riley)
        self.as_user(self.jordan)
        self.assertContains(c.get("/?tab=friends"), "First post from Riley")
        self.assertTrue(c.post(f"/posts/{post.pk}/like", **FETCH).json()["liked"])
        self.assertTrue(c.post(f"/posts/{post.pk}/comment", {"text": "Welcome!"}, **FETCH).json()["ok"])
        self.as_user(riley)
        self.assertContains(c.get("/"), "Welcome!")

        # 8. Riley cancels the RSVP, leaves the club, blocks Jordan → Jordan loses access to Riley's content.
        self.assertEqual(c.post(f"/events/{event_id}/rsvp/cancel", **FETCH).status_code, 200)
        self.assertFalse(RSVP.objects.filter(event_id=event_id, user=riley).exists())
        self.assertEqual(c.post("/clubs/c_code/leave", **FETCH).status_code, 200)
        self.assertEqual(c.get(f"/events/{event_id}").status_code, 404)  # members-only, no longer a member
        self.assertEqual(c.post("/people/u_jordan/block", **FETCH).status_code, 200)
        self.as_user(self.jordan)
        self.assertNotContains(c.get("/?tab=friends"), "First post from Riley")
        self.assertEqual(c.post(f"/posts/{post.pk}/like").status_code, 404)

        # 9. Riley signs out → gated again.
        self.as_user(riley)
        c.post("/signout")
        self.assertEqual(c.get("/").status_code, 302)

    def test_non_bc_account_is_refused(self):
        google_sign_in(self.client, "someone@gmail.com", name="Some One")
        self.assertFalse(User.objects.filter(email="someone@gmail.com").exists())
        self.assertEqual(self.client.get("/").status_code, 302)


class FailModeMutationTests(SeededE2E):
    """?fail=1 makes every mutation fail without touching the database."""

    def test_no_writes_in_fail_mode(self):
        self.as_user(self.jordan)
        self.client.get("/?fail=1")
        counts = (Post.objects.count(), Message.objects.count(), RSVP.objects.count(), Event.objects.count())
        for path, data in (("/post/new", {"body": "x"}), ("/messages/t_mateo/send", {"text": "x"}),
                           ("/events/e_mini_hack/rsvp", {}), ("/events/create", event_form())):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path, data, **FETCH).status_code, 503)
        self.assertEqual(counts, (Post.objects.count(), Message.objects.count(), RSVP.objects.count(), Event.objects.count()))
