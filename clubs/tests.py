"""Clubs pages (spec §11.6): directory, create, club page states, officer dashboard, files."""

import shutil
import tempfile
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings

from accounts.models import User
from core import clock
from feed.models import Post

from .models import Club, ClubAlert, ClubFile, JoinRequest, Membership

FETCH = {"HTTP_X_REQUESTED_WITH": "fetch"}


class ClubsTestBase(TestCase):
    def setUp(self):
        clock.reset()
        call_command("seed", verbosity=0)
        self.jordan = User.objects.get(pk="u_jordan")
        self.amara = User.objects.get(pk="u_amara")
        self.client.force_login(self.jordan)

    def tearDown(self):
        clock.reset()

    def text(self, url, **kw):
        r = self.client.get(url, **kw)
        self.assertEqual(r.status_code, 200, url)
        return r.content.decode()


class DirectoryTests(ClubsTestBase):
    def test_directory_for_you(self):
        html = self.text("/clubs")
        self.assertIn("Clubs for you", html)
        self.assertIn("Running + music", html)
        self.assertIn("My clubs · 3", html)
        self.assertIn('href="/clubs/new"', html)
        self.assertIn("Create a club or group", html)
        # For you includes member cards (Following) and suggestions to follow.
        self.assertIn("Following", html)
        self.assertIn("Music Club", html)
        # Card meta: members · friends; meets text.
        self.assertIn("Saturdays 9am at the Reservoir", html)
        self.assertNotIn("0 friends", html)

    def test_browse_category_filter(self):
        r = self.client.get("/clubs?tab=browse&category=Arts")
        names = [c.name for c, _ in r.context["browse"]]
        self.assertEqual(names, ["Music Club", "Photography Club"])
        r = self.client.get("/clubs?tab=browse")
        names = [c.name for c, _ in r.context["browse"]]
        self.assertEqual(names, sorted(names))
        self.assertIn("Student Programs", names)

    def test_my_clubs_roles(self):
        r = self.client.get("/clubs?tab=mine")
        self.assertEqual({c.pk for c, _ in r.context["mine"]}, {"c_run", "c_dss", "c_photo"})
        html = r.content.decode()
        self.assertIn(">Officer<", html)
        self.assertIn(">Member<", html)
        self.assertIn("My clubs</div>", html)  # desktop center heading

    def test_desktop_create_modal_opens_on_load(self):
        html = self.text("/clubs?create=1")
        self.assertIn('id="d-create-club" hidden data-open-on-load', html)
        html = self.text("/clubs")
        self.assertNotIn("data-open-on-load", html)

    def test_fail_mode_shows_error(self):
        html = self.text("/clubs?fail=1")
        self.assertIn("Couldn’t load clubs.", html)
        self.assertIn("Retry", html)
        self.text("/clubs?fail=0")


class CreateTests(ClubsTestBase):
    def post_new(self, **over):
        data = {"type": "club", "name": "Heights Climbing Crew", "category": "Sports",
                "bio": "Bouldering sessions every week for all levels.", "privacy": "public", "group_chat": "1", "src": "m"}
        data.update(over)
        return self.client.post("/clubs/new", data)

    def test_new_page(self):
        html = self.text("/clubs/new")
        self.assertIn("Verification — open decision", html)
        self.assertIn("New clubs go to a review queue", html)  # full note on mobile
        self.assertIn("New clubs are reviewed before", html)  # short note in the desktop modal
        self.assertIn("Submit for review", html)
        self.assertIn("Discard this club?", html)
        self.assertNotIn('class="tabbar"', html)

    def test_create_pending_visible_only_to_creator(self):
        r = self.post_new()
        self.assertRedirects(r, "/clubs?tab=mine", fetch_redirect_response=False)
        club = Club.objects.get(name="Heights Climbing Crew")
        self.assertEqual(club.status, "pending")
        self.assertTrue(Membership.objects.filter(club=club, user=self.jordan, role="officer", title="President").exists())
        self.assertTrue(club.has_group_chat)
        r = self.client.get("/clubs?tab=mine")
        self.assertIn("Submitted. Pending review, usually within 2 days", r.content.decode())
        self.assertIn("Pending review", r.content.decode())
        self.assertIn(club.pk, [c.pk for c, _ in r.context["pending"]])
        self.assertNotIn(club.pk, [c.pk for c, _ in r.context["browse"]])
        self.assertIn("Pending review", self.text(f"/clubs/{club.pk}"))
        self.client.force_login(self.amara)
        self.assertEqual(self.client.get(f"/clubs/{club.pk}").status_code, 404)
        r = self.client.get("/clubs?tab=browse")
        self.assertNotIn("Heights Climbing Crew", r.content.decode())

    def test_create_validation_keeps_values(self):
        r = self.post_new(name="BC", bio="Too short")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn("Use 3 to 60 characters.", html)
        self.assertIn("Add a description of at least 20 characters.", html)
        self.assertIn('value="BC"', html)
        self.assertIn("Too short</textarea>", html)
        r = self.post_new(name="bc running club")
        self.assertIn("A club with that name already exists.", r.content.decode())
        self.assertFalse(Club.objects.filter(status="pending").exists())

    def test_create_from_desktop_modal_errors_reopen_modal(self):
        r = self.post_new(src="d", name="", privacy="private")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn("data-open-on-load", html)
        self.assertIn("Use 3 to 60 characters.", html)
        self.assertIn('<option value="private" selected>', html)

    def test_create_private_group_without_chat(self):
        self.post_new(type="group", privacy="private", group_chat="0")
        club = Club.objects.get(name="Heights Climbing Crew")
        self.assertEqual((club.type, club.privacy, club.has_group_chat), ("group", "private", False))


class ClubPageTests(ClubsTestBase):
    def test_officer_state(self):
        html = self.text("/clubs/c_run")
        self.assertIn("BC Running Club", html)
        self.assertIn("Sports · Chestnut Hill", html)
        self.assertIn("Officers · 4", html)
        self.assertIn("Events lead", html)
        self.assertIn('aria-label="Officer dashboard"', html)
        self.assertIn("Group chat", html)
        self.assertIn('data-confirm="m-leave"', html)
        self.assertIn("Upcoming runs", html)
        self.assertIn("Weekly meetup", html)
        self.assertIn("Post to BC Running Club…", html)
        self.assertIn("/post/new?club=c_run", html)
        self.assertIn("/?compose=1&amp;club=c_run", html)
        self.assertIn("Officer view", html)
        self.assertIn("Pinned", html)
        self.assertNotIn("The group chat is members only", html)
        self.assertIn('href="/clubs/c_run/files"', html)

    def test_member_state(self):
        html = self.text("/clubs/c_dss")
        self.assertIn("Group chat", html)
        self.assertIn("Following", html)
        self.assertNotIn('aria-label="Officer dashboard"', html)
        self.assertNotIn("Officer view", html)
        self.assertIn("Upcoming sessions", html)
        self.assertIn("Events · 3", html)
        self.assertIn('id="d-members"', html)

    def test_non_member_state(self):
        html = self.text("/clubs/c_music")
        self.assertIn('name="long" value="1"', html)
        self.assertIn("Follow</button>", html)
        self.assertIn("Message</button>", html)
        self.assertIn('aria-label="Get club alerts"', html)
        self.assertIn("The group chat is members only", html)
        self.assertIn("Follow to chat, post and see who’s coming to each show.", html)
        self.assertIn("Follow the club", html)
        self.assertNotIn("Post to Music Club…", html)
        self.assertNotIn('id="d-members"', html)

    def test_officer_chat_button(self):
        # Amara (connected to Jordan) looks at Running Club: Jordan's row is a DM form; others link to profiles.
        self.client.force_login(self.amara)
        html = self.text("/clubs/c_run")
        self.assertIn('action="/people/u_jordan/dm"', html)
        self.assertIn('href="/u/u_maya" aria-label="Message Maya"', html)

    def test_follow_and_leave(self):
        r = self.client.post("/clubs/c_music/follow", {"long": "1"}, **FETCH)
        self.assertEqual(r.json()["toast"], "Following Music Club. First show added to your calendar")
        self.assertTrue(Membership.objects.filter(club_id="c_music", user=self.jordan).exists())
        html = self.text("/clubs/c_music")
        self.assertIn("Group chat", html)
        self.client.post("/clubs/c_music/leave", **FETCH)
        self.assertFalse(Membership.objects.filter(club_id="c_music", user=self.jordan).exists())

    def test_alerts_toggle(self):
        self.client.post("/clubs/c_music/alerts", **FETCH)
        self.assertTrue(ClubAlert.objects.filter(club_id="c_music", user=self.jordan).exists())
        self.assertIn('aria-pressed="true"', self.text("/clubs/c_music"))

    def test_private_club_lock(self):
        Club.objects.filter(pk="c_music").update(privacy="private", type="group")
        html = self.text("/clubs/c_music")
        self.assertIn("This group is private", html)
        self.assertIn("Request to join to see posts and events.", html)
        self.assertIn("Request to join", html)
        self.assertNotIn("Fresh from the club", html)
        r = self.client.post("/clubs/c_music/follow", {"long": "1"}, **FETCH)
        self.assertEqual(r.json()["toast"], "Request sent to the officers")
        self.assertTrue(JoinRequest.objects.filter(club_id="c_music", user=self.jordan).exists())
        self.assertIn("Requested", self.text("/clubs/c_music"))

    def test_unknown_club_404(self):
        self.assertEqual(self.client.get("/clubs/c_nope").status_code, 404)


class ManageTests(ClubsTestBase):
    def test_dashboard(self):
        html = self.text("/clubs/c_run/manage")
        self.assertIn("Officer dashboard", html)
        self.assertIn("You’re an officer", html)
        self.assertIn("Weekly meetup", html)
        self.assertIn("42 <span", html)
        self.assertIn("going of 60 invited", html)
        progress = html.split('class="progress"', 1)[1].split("</div>", 1)[0]
        self.assertEqual(progress.count('class="on"'), 4)
        self.assertIn("See RSVP list", html)
        self.assertIn("/events/e_run_weekly/rsvps.csv", html)
        self.assertIn("Export CSV", html)
        self.assertIn("1 announcement per week keeps the feed quiet", html)
        self.assertIn("/events/new?host=c_run", html)
        self.assertIn("Start another club or group", html)
        self.assertIn("Copy invite link", html)
        self.assertIn('data-copy-toast="Invite link copied"', html)

    def test_non_officer_redirects(self):
        r = self.client.get("/clubs/c_dss/manage")
        self.assertRedirects(r, "/clubs/c_dss", fetch_redirect_response=False)

    def test_announcement_weekly_limit(self):
        r = self.client.post("/clubs/c_run/announce", {"text": "Bring water Saturday."}, **FETCH)
        data = r.json()
        self.assertTrue(data["ok"])
        n = Club.objects.get(pk="c_run").member_count
        self.assertEqual(data["toast"], f"Announcement sent to {n} members")
        self.assertIn("#m-announce", data["replace"])
        self.assertIn("Next announcement available Monday", data["replace"]["#d-announce"])
        self.assertTrue(Post.objects.filter(club_id="c_run", announcement=True, pinned=True).exists())
        r = self.client.post("/clubs/c_run/announce", {"text": "Again"}, **FETCH)
        self.assertFalse(r.json()["ok"])
        self.assertIn("already announced this week", r.json()["error"])
        html = self.text("/clubs/c_run/manage")
        self.assertIn("Next announcement available Monday", html)
        self.assertIn('placeholder="Write an update…" aria-label="Announcement" maxlength="500" disabled', html)
        # A new calendar week resets the limit.
        clock.advance(timedelta(days=7))
        self.assertIn("1 announcement per week keeps the feed quiet", self.text("/clubs/c_run/manage"))

    def test_announce_requires_officer_and_text(self):
        r = self.client.post("/clubs/c_run/announce", {"text": "  "}, **FETCH)
        self.assertEqual(r.json()["error"], "Write an update first.")
        r = self.client.post("/clubs/c_dss/announce", {"text": "Hi"}, **FETCH)
        self.assertEqual(r.json()["error"], "Only officers can send announcements.")

    def test_join_request_approval(self):
        Club.objects.filter(pk="c_run").update(privacy="private")
        JoinRequest.objects.create(user=self.amara, club_id="c_run")
        html = self.text("/clubs/c_run/manage")
        self.assertIn("Join requests · 1", html)
        req = JoinRequest.objects.get(user=self.amara)
        r = self.client.post(f"/clubs/c_run/requests/{req.pk}/approve", **FETCH)
        self.assertTrue(r.json()["ok"])
        self.assertTrue(Membership.objects.filter(club_id="c_run", user=self.amara).exists())
        self.assertFalse(JoinRequest.objects.exists())

    def test_officer_tools_page(self):
        r = self.client.get("/clubs/officer")
        self.assertRedirects(r, "/clubs/c_run/manage", fetch_redirect_response=False)
        self.client.force_login(self.amara)
        html = self.text("/clubs/officer")
        self.assertIn("You’re not an officer of any club yet.", html)
        self.assertIn("Create a club or group", html)


class FilesTests(ClubsTestBase):
    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media, ignore_errors=True)
        super().tearDown()

    def test_files_list(self):
        html = self.text("/clubs/c_run/files")
        self.assertIn("Club files", html)
        self.assertIn("Fall race calendar.pdf", html)
        self.assertIn("120 KB · uploaded by Maya R.", html)
        self.assertIn("Upload file", html)
        html = self.text("/clubs/c_dss/files")
        self.assertIn("Intro to Pandas slides.pdf", html)
        self.assertNotIn("Upload file", html)
        self.assertIn("No files yet.", self.text("/clubs/c_music/files"))

    def test_upload(self):
        f = SimpleUploadedFile("route-map.pdf", b"x" * 2048, content_type="application/pdf")
        r = self.client.post("/clubs/c_run/files", {"file": f})
        self.assertRedirects(r, "/clubs/c_run/files", fetch_redirect_response=False)
        row = ClubFile.objects.get(name="route-map.pdf")
        self.assertEqual(row.size_label, "2 KB")
        html = self.text("/clubs/c_run/files")
        self.assertIn("2 KB · uploaded by Jordan D.", html)

    def test_upload_limits(self):
        big = SimpleUploadedFile("huge.pdf", b"x" * (10 * 1024 * 1024 + 1))
        r = self.client.post("/clubs/c_run/files", {"file": big}, **FETCH)
        self.assertEqual(r.json()["error"], "Files can be up to 10 MB.")
        small = SimpleUploadedFile("a.pdf", b"x")
        r = self.client.post("/clubs/c_dss/files", {"file": small}, **FETCH)
        self.assertEqual(r.json()["error"], "Only officers can upload files.")
        self.assertFalse(ClubFile.objects.filter(name__in=["huge.pdf", "a.pdf"]).exists())
