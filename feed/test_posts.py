"""Home: student posts — compose, validation, like, comment, tabs, interest filters, blocking, fail mode."""

from django.core.management import call_command
from django.test import TestCase

from accounts import services as acc
from accounts.models import User
from core import clock
from feed import services as svc
from feed.models import Post, PostComment

FETCH = {"HTTP_X_REQUESTED_WITH": "fetch"}


class PostTestBase(TestCase):
    def setUp(self):
        clock.reset()
        call_command("seed", verbosity=0)
        self.me = User.objects.get(pk="u_jordan")
        self.client.force_login(self.me)

    def tearDown(self):
        clock.reset()


class HomeRenderTests(PostTestBase):
    def test_home_shows_composer_and_friends_posts(self):
        html = self.client.get("/").content.decode()
        self.assertIn("Share something with BC", html)
        self.assertIn("Anyone up for a run before class?", html)  # p_mateo, a connection
        self.assertIn('action="/posts/p_mateo/like"', html)
        self.assertIn("I’m in, see you at the gate.", html)  # seeded comment
        # The event feed moved to its own pages.
        self.assertEqual(self.client.get("/events").status_code, 200)
        self.assertEqual(self.client.get("/events/discover").status_code, 200)

    def test_compose_param_opens_composer(self):
        self.assertEqual(self.client.get("/?compose=1").status_code, 200)

    def test_post_new_page_renders(self):
        self.assertContains(self.client.get("/post/new"), 'name="body"')

    def test_fail_mode_shows_error_state(self):
        html = self.client.get("/?fail=1").content.decode()
        self.assertIn("Couldn’t load your feed", html)
        self.assertNotIn("Anyone up for a run before class?", html)
        self.client.get("/?fail=0")

    def test_unknown_tab_falls_back_to_all(self):
        self.assertEqual(self.client.get("/?tab=nope").status_code, 200)


class ComposeTests(PostTestBase):
    def test_form_post_creates_and_redirects_home(self):
        r = self.client.post("/post/new", {"body": "Pickup frisbee at 4", "tags": ["Sports", "Bogus"]})
        self.assertRedirects(r, "/", fetch_redirect_response=False)
        post = Post.objects.get(body="Pickup frisbee at 4")
        self.assertEqual(post.author_user, self.me)
        self.assertEqual(post.interest_tags, ["Sports"])  # unknown tags dropped
        self.assertContains(self.client.get("/"), "Pickup frisbee at 4")

    def test_ajax_post_returns_redirect_json(self):
        r = self.client.post("/post/new", {"body": "hello"}, **FETCH)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["redirect"], "/")

    def test_link_only_post_gets_scheme(self):
        self.client.post("/post/new", {"link": "bc.edu/news"})
        self.assertEqual(Post.objects.get(author_user=self.me).link, "https://bc.edu/news")

    def test_empty_post_is_rejected(self):
        r = self.client.post("/post/new", {"body": "   "})
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, "Write something or paste a link.", status_code=400)
        self.assertFalse(Post.objects.filter(author_user=self.me).exists())

    def test_bad_link_rejected_and_inline_error_from_home(self):
        r = self.client.post("/post/new", {"body": "x", "link": "not a link", "src": "home"})
        self.assertContains(r, "That doesn’t look like a link.")
        self.assertFalse(Post.objects.filter(author_user=self.me).exists())

    def test_ajax_validation_error_replaces_form(self):
        r = self.client.post("/post/new", {"body": "", "src": "home"}, **FETCH).json()
        self.assertIn("#d-post-form", r["replace"])
        self.assertIn("Write something or paste a link.", r["replace"]["#d-post-form"])

    def test_too_long_body_rejected(self):
        self.assertEqual(svc.validate_post(svc.NewPost(body="a" * 2001)),
                         {"body": "Keep it under 2,000 characters."})

    def test_fail_mode_blocks_posting(self):
        self.client.get("/?fail=1")
        r = self.client.post("/post/new", {"body": "nope"}, **FETCH)
        self.assertEqual(r.status_code, 503)
        self.assertFalse(Post.objects.filter(author_user=self.me).exists())


class LikeCommentTests(PostTestBase):
    def test_like_toggles(self):
        before = Post.objects.get(pk="p_mateo").like_count
        r = self.client.post("/posts/p_mateo/like", **FETCH).json()
        self.assertEqual((r["liked"], r["count"]), (True, before + 1))
        r = self.client.post("/posts/p_mateo/like", **FETCH).json()
        self.assertEqual((r["liked"], r["count"]), (False, before))

    def test_like_requires_post(self):
        self.assertEqual(self.client.get("/posts/p_mateo/like").status_code, 405)

    def test_like_missing_post_404(self):
        self.assertEqual(self.client.post("/posts/nope/like").status_code, 404)

    def test_comment_appends_and_counts(self):
        r = self.client.post("/posts/p_mateo/comment", {"text": "  Count me in  "}, **FETCH).json()
        self.assertTrue(r["ok"])
        self.assertIn("Count me in", r["append"][".post-cmts-p_mateo"])
        self.assertIn(">2<", r["replace"][".cmt-count-p_mateo"])
        self.assertEqual(PostComment.objects.filter(post_id="p_mateo", author=self.me).get().text, "Count me in")

    def test_blank_comment_rejected(self):
        r = self.client.post("/posts/p_mateo/comment", {"text": " "}, **FETCH)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"], "Write a comment first.")

    def test_comment_truncated_to_500(self):
        self.client.post("/posts/p_mateo/comment", {"text": "x" * 600}, **FETCH)
        self.assertEqual(len(PostComment.objects.get(author=self.me).text), 500)


class BlockingTests(PostTestBase):
    def test_blocked_authors_posts_hidden_and_unreachable(self):
        acc.block(self.me, User.objects.get(pk="u_mateo"))
        self.assertNotContains(self.client.get("/"), "Anyone up for a run before class?")
        self.assertEqual(self.client.post("/posts/p_mateo/like").status_code, 404)
        self.assertEqual(self.client.post("/posts/p_mateo/comment", {"text": "hi"}).status_code, 404)

    def test_block_works_both_ways(self):
        acc.block(User.objects.get(pk="u_mateo"), self.me)
        self.assertNotContains(self.client.get("/"), "Anyone up for a run before class?")


class TabAndFilterTests(PostTestBase):
    def post_by(self, uid, body, tags):
        return Post.objects.create(author_user_id=uid, body=body, interest_tags=tags)

    def test_friends_tab_is_connections_and_me(self):
        mine = self.post_by("u_jordan", "my own", [])
        stranger = self.post_by("u_kai", "stranger post", [])
        ids = [c.post.pk for c in svc.home_posts(self.me, "friends", svc.HomeFilters())]
        self.assertIn("p_mateo", ids)
        self.assertIn(mine.pk, ids)
        self.assertNotIn(stranger.pk, ids)

    def test_suggested_tab_matches_my_interests(self):
        self.me.interests = ["Music"]
        self.me.save()
        hit = self.post_by("u_kai", "jam session", ["Music"])
        miss = self.post_by("u_kai", "chess", ["Board Games"])
        cards = svc.home_posts(self.me, "suggested", svc.HomeFilters())
        ids = [c.post.pk for c in cards]
        self.assertIn(hit.pk, ids)
        self.assertNotIn(miss.pk, ids)
        self.assertTrue(all(c.suggested and c.meta == "Suggested" for c in cards))

    def test_all_tab_mixes_in_a_suggestion(self):
        self.me.interests = []
        self.me.save()
        stranger = self.post_by("u_kai", "stranger", [])
        ids = [c.post.pk for c in svc.home_posts(self.me, "all", svc.HomeFilters())]
        self.assertIn("p_mateo", ids)
        self.assertIn(stranger.pk, ids)

    def test_interest_filter_saved_in_session_and_applied(self):
        r = self.client.get("/", {"f": "1", "interest": ["Coding", "Junk"], "tab": "friends"})
        self.assertRedirects(r, "/?tab=friends", fetch_redirect_response=False)
        self.assertEqual(self.client.session["home_filters"], {"interests": ["Coding"]})
        html = self.client.get("/").content.decode()
        self.assertIn("Looking for a study partner.", html)  # p_amara, tagged Coding
        self.assertNotIn("Anyone up for a run before class?", html)  # p_mateo, Running only
        self.client.get("/", {"f": "1"})  # clear
        self.assertContains(self.client.get("/"), "Anyone up for a run before class?")

    def test_filter_redirect_ignores_bad_tab(self):
        self.assertRedirects(self.client.get("/", {"f": "1", "tab": "evil"}), "/", fetch_redirect_response=False)
