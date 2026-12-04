"""Page tests for onboarding steps 2–4, profile, other students' profiles and settings."""

import re
import shutil
import tempfile
from io import StringIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings

from django.db.models import Q
from accounts import services as svc
from accounts.testing import FAKE_GOOGLE, google_sign_in
from accounts.models import Connection, Report, User
from django.utils.html import escape

from core.interests import INTERESTS
from messaging.models import Thread

AJAX = {"HTTP_X_REQUESTED_WITH": "fetch"}
PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
)


class SeededTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed", stdout=StringIO())

    def setUp(self):
        self.jordan = User.objects.get(pk="u_jordan")
        self.client.force_login(self.jordan)

    def text(self, resp) -> str:
        return resp.content.decode()


# ---------------------------------------------------------------- profile

class ProfileTests(SeededTestCase):
    def test_clubs_tab_shows_own_memberships(self):
        from clubs.services import create_club

        club = create_club(self.jordan, name="Profile Chess Club", category="Games & fandom", description="Chess.")
        html = self.text(self.client.get("/profile?tab=clubs"))
        self.assertIn(f'href="/clubs/{club.pk}"', html)
        self.assertIn("Profile Chess Club", html)

    def test_connected_profile_clubs_follow_privacy_setting(self):
        from clubs.services import create_club

        other = User.objects.get(pk="u_sarah")
        club = create_club(other, name="Sarah Chess Club", category="Games & fandom", description="Chess.")
        url = f"/u/{other.pk}?tab=clubs"
        self.assertContains(self.client.get(url), f'href="/clubs/{club.pk}"')
        self.client.force_login(other)
        self.client.post("/settings/privacy", {"privacy_clubs": "private"})
        other.refresh_from_db()
        self.assertEqual(other.privacy_clubs, "private")
        self.client.force_login(self.jordan)
        self.assertNotContains(self.client.get(url), f'href="/clubs/{club.pk}"')

    def test_interests_sit_right_under_major_minor_and_year(self):
        html = self.text(self.client.get("/profile"))
        line = html.index("Computer Science major · Economics minor · Class of 2029")
        for interest in self.jordan.interests:  # Running, Music, Coding
            self.assertIn(f'<span class="chip">{interest}</span>', html)
        first_chip = html.index('<span class="chip">Running</span>')
        bio = html.index("Freshman looking for running buddies")
        self.assertLess(line, bio)             # mobile: bio comes straight after the major line ...
        self.assertLess(bio, first_chip)       # ... and before the interests
        self.assertEqual(html.count(f'<div class="sm" style="margin-top:8px">{self.jordan.bio}</div>'), 2)  # bio shown in both the mobile and desktop headers
        self.assertEqual(html.count('style="margin-top:10px" aria-label="Interests"'), 2)  # shown in both the mobile and desktop headers

    def test_profile_tabs_following_first_then_activity_tabs(self):
        html = self.text(self.client.get("/profile"))
        for p in ("m", "d"):
            order = [html.index(f'data-tab="{p}-p-{v}"') for v in ("following", "upcoming", "clubs", "listings")]
            self.assertEqual(order, sorted(order))
            self.assertIn(f'id="{p}-p-upcoming" role="tabpanel" class="stack" hidden', html)
        self.assertNotIn("Coming soon", html)  # every tab is live now
        self.assertIn('id="d-p-upcoming" role="tabpanel"', html)

    def test_profile_tab_param_opens_that_tab(self):
        html = self.text(self.client.get("/profile?tab=listings"))
        self.assertNotIn('id="d-p-listings" role="tabpanel" class="stack" hidden', html)
        self.assertIn('id="d-p-following" role="tabpanel" class="stack" hidden', html)
        self.assertIn('id="d-p-upcoming" role="tabpanel" class="stack" hidden',
                      self.text(self.client.get("/profile?tab=bogus")))

    def test_profile_name_uses_the_page_font_not_the_serif(self):
        self.assertIn('class="h1 name-plain"', self.text(self.client.get("/profile")))
        other = self.text(self.client.get("/u/u_amara"))
        self.assertIn("name-plain", other)
        self.assertIn("name-plain", self.text(self.client.get("/u/u_mike")))
        css = open("static/css/editorial.css", encoding="utf-8").read()
        self.assertIn(".h1.name-plain", css)

    @override_settings(MEDIA_ROOT=tempfile.mkdtemp())
    def test_photo_picker_previews_and_saves_on_demand(self):
        from django.conf import settings

        self.addCleanup(shutil.rmtree, settings.MEDIA_ROOT, ignore_errors=True)
        html = self.text(self.client.get("/profile"))
        self.assertNotIn("data-autosubmit", html.split("data-photo-form")[1].split("</form>")[0])  # picking a file doesn't upload
        for s in ["Choose a photo", "Save photo", "data-photo-preview", "Nothing changes until you save."]:
            self.assertIn(s, html)
        # the real save is still the same endpoint, validated on the server
        f = SimpleUploadedFile("me.png", PNG, content_type="image/png")
        r = self.client.post("/profile/photo", {"action": "upload", "photo": f}, **AJAX)
        self.assertTrue(r.json()["ok"])
        self.jordan.refresh_from_db()
        self.assertTrue(self.jordan.photo)
        # each save gets a new file name (so the browser can't show a cached old photo), and the old file is gone
        first = self.jordan.photo.name
        f2 = SimpleUploadedFile("me2.png", PNG, content_type="image/png")
        self.assertTrue(self.client.post("/profile/photo", {"action": "upload", "photo": f2}, **AJAX).json()["ok"])
        self.jordan.refresh_from_db()
        self.assertNotEqual(self.jordan.photo.name, first)
        self.assertFalse(self.jordan.photo.storage.exists(first))
        self.assertIn(self.jordan.photo.url, self.text(self.client.get("/profile")))
        # the response refreshes every copy of your avatar, including the desktop nav, so none points at the deleted file
        self.assertIn("[data-me-av]", r.json()["replace"])
        self.assertIn("data-me-av", self.text(self.client.get("/profile")))

    def test_photo_save_in_edit_modal_keeps_the_modal_open(self):
        html = self.text(self.client.get("/profile"))
        inline = html.split('data-photo-opts="inline"')[1].split("</div>\n</div>")[0]
        overlay = html.split('data-photo-opts="overlay"')[1].split("</div>\n</div>")[0]
        self.assertNotIn("data-close-on-success", inline)  # saving a photo mustn't close Edit profile and lose unsaved edits
        self.assertIn("data-close-on-success", overlay)

    def test_profile_both_layouts(self):
        r = self.client.get("/profile")
        self.assertEqual(r.status_code, 200)
        html = self.text(r)
        for copy in ["Jordan D. ’29", "Computer Science major · Economics minor · Class of 2029",
                     "Freshman looking for running buddies and an Econ study group.",
                     'aria-label="Share profile"', "All settings →", "People you may know", "People · 5"]:
            self.assertIn(copy, html)
        for retired in ["RSVPs ·", "Clubs &amp; groups", "Post a listing", "Open full calendar"]:
            self.assertNotIn(retired, html)


    def test_following_deep_link_shows_connections(self):
        html = self.text(self.client.get("/profile?tab=following"))
        self.assertIn('id="m-p-following" role="tabpanel" class="stack">', html)
        self.assertIn('id="d-p-following" role="tabpanel" class="stack">', html)
        self.assertIn("People · 5", html)
        self.assertNotIn('id="m-p-rsvps"', html)

    def test_edit_query_opens_modal(self):
        self.assertNotIn("data-open-on-load", self.text(self.client.get("/profile")))
        self.assertIn('data-dirty-confirm="d-discard" data-open-on-load', self.text(self.client.get("/profile?edit=1")))


    def test_edit_page_and_save(self):
        r = self.client.get("/profile/edit")
        self.assertEqual(r.status_code, 200)
        html = self.text(r)
        for s in ["Edit profile", "Change photo", "Save changes", "Discard changes?", "Bio &amp; interests visible to",
                  "Messaging is always limited to your connections.", 'form="m-edit-form"']:
            self.assertIn(s, html)
        r = self.client.post("/profile/edit", {
            "class_year": "2029", "major": "Computer Science", "second_major": "",
            "minor": "Economics", "bio": "New bio.", "interests": ["Running", "Outdoors", "Board Games"],
            "privacy_bio_interests": "connections",
        })
        self.assertRedirects(r, "/profile", fetch_redirect_response=False)
        self.jordan.refresh_from_db()
        self.assertEqual(self.jordan.bio, "New bio.")
        self.assertEqual(self.jordan.interests, ["Running", "Outdoors", "Board Games"])
        self.assertEqual(self.jordan.privacy_bio_interests, "connections")

    def test_name_cannot_be_edited(self):
        html = self.text(self.client.get("/profile/edit"))
        self.assertNotIn('name="name"', html)
        self.assertIn("It can’t be changed.", html)
        self.client.post("/profile/edit", {"name": "Hacker H.", "class_year": "2029", "major": "Computer Science"})
        self.jordan.refresh_from_db()
        self.assertEqual(self.jordan.name, "Jordan D.")

    def test_edit_requires_three_to_ten_interests(self):
        base = {"class_year": "2029", "major": "Computer Science"}
        r = self.client.post("/profile/edit", base | {"interests": ["Running", "Music"]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Pick at least 3 interests.", self.text(r))
        r = self.client.post("/profile/edit", base | {"interests": INTERESTS[:11]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Pick up to 10 interests.", self.text(r))
        self.jordan.refresh_from_db()
        self.assertEqual(self.jordan.interests, ["Running", "Music", "Coding"])  # unchanged

    def test_edit_validation(self):
        r = self.client.post("/profile/edit", {
            "class_year": "2029", "major": "Economics", "minor": "Economics",
        })
        self.assertEqual(r.status_code, 400)
        self.assertIn("Pick a different subject than your major.", self.text(r))
        self.jordan.refresh_from_db()
        self.assertEqual(self.jordan.major, "Computer Science")

    def test_remove_connection_updates_profile(self):
        self.client.post("/people/u_mike/remove", **AJAX)
        self.assertFalse(svc.are_connected(self.jordan, User.objects.get(pk="u_mike")))
        self.assertIn("People · 4", self.text(self.client.get("/profile")))


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class PhotoTests(SeededTestCase):
    @classmethod
    def tearDownClass(cls):
        from django.conf import settings

        shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)
        super().tearDownClass()

    def test_upload_remove(self):
        f = SimpleUploadedFile("me.png", PNG, content_type="image/png")
        r = self.client.post("/profile/photo", {"action": "upload", "photo": f}, **AJAX)
        self.assertEqual(r.json()["toast"], "Photo updated")
        self.assertIn("[data-photo-av]", r.json()["replace"])
        self.jordan.refresh_from_db()
        self.assertTrue(self.jordan.photo)
        r = self.client.post("/profile/photo", {"action": "remove"}, **AJAX)
        self.assertEqual(r.json()["toast"], "Photo removed")
        self.jordan.refresh_from_db()
        self.assertFalse(self.jordan.photo)
        self.assertFalse(self.jordan.use_google_photo)

    def test_rejects_large_and_non_images(self):
        big = SimpleUploadedFile("big.png", b"0" * (4 * 1024 * 1024 + 1), content_type="image/png")
        r = self.client.post("/profile/photo", {"action": "upload", "photo": big}, **AJAX)
        self.assertEqual(r.json()["error"], "Images can be up to 4 MB.")
        txt = SimpleUploadedFile("a.txt", b"hi", content_type="text/plain")
        r = self.client.post("/profile/photo", {"action": "upload", "photo": txt}, **AJAX)
        self.assertFalse(r.json()["ok"])


# ---------------------------------------------------------------- other student

class OtherProfileTests(SeededTestCase):
    def test_self_redirects(self):
        self.assertRedirects(self.client.get("/u/u_jordan"), "/profile", fetch_redirect_response=False)

    def test_connected(self):
        html = self.text(self.client.get("/u/u_sarah"))
        for copy in ["Sarah K. ’26", '<span class="badge ok">Connected</span>', "Communication major",
                     'action="/people/u_sarah/dm"', 'data-report="user:u_sarah"', "Remove connection"]:
            self.assertIn(copy, html)
        self.assertNotIn("Connect to see more", html)
        self.assertNotIn("Listings ·", html)

    def test_connected_activity_tabs(self):
        html = self.text(self.client.get("/u/u_sarah"))
        for p in ("m", "d"):
            for value in ("upcoming", "clubs", "listings"):
                self.assertIn(f'data-tab="{p}-p-{value}"', html)
        self.assertIn("Sarah isn’t going to or hosting any upcoming events you can see.", html)
        self.assertNotIn('data-tab-value="following"', html)  # your own connections list only
        self.assertIn('id="d-p-clubs" role="tabpanel" class="stack" hidden', html)
        html = self.text(self.client.get("/u/u_sarah?tab=clubs"))
        self.assertNotIn('id="d-p-clubs" role="tabpanel" class="stack" hidden', html)

    def test_activity_tabs_need_a_connection(self):
        html = self.text(self.client.get("/u/u_kai"))
        self.assertNotIn('data-tab="d-p-upcoming"', html)
        self.assertNotIn("any upcoming events you can see", html)

    def test_not_connected_privacy(self):
        dana = User.objects.get(pk="u_dana")
        html = self.text(self.client.get("/u/u_dana"))
        self.assertIn("Not connected", html)
        self.assertIn("Economics major · Class of 2028", html)
        self.assertIn("Connect to see more", html)
        self.assertIn("Dana’s bio and interests are only visible to connections.", html)
        self.assertNotIn(dana.bio, html)
        self.assertIn("Message unlocks after Dana accepts", html)
        self.assertIn("Message locked", html)
        # Dana already asked Jordan: Accept + Decline
        self.assertIn('action="/people/u_dana/accept"', html)
        self.assertIn('action="/people/u_dana/decline"', html)
        self.assertIn('data-block="u_dana"', html)

    def test_visible_bio_and_connection_action(self):
        html = self.text(self.client.get("/u/u_kai"))
        self.assertIn("Math, miles and photos of both.", html)
        self.assertIn('action="/people/u_kai/connect"', html)
        self.assertNotIn("Connect to see more", html)

    def test_connect_then_request_sent(self):
        r = self.client.post("/people/u_kai/connect", **AJAX)
        self.assertTrue(r.json()["ok"])
        self.assertIn("Request sent", self.text(self.client.get("/u/u_kai")))
        self.assertIn("Request sent", self.text(self.client.get("/u/u_nora")))


    def test_blocked_and_unknown_404(self):
        svc.block(self.jordan, User.objects.get(pk="u_kai"))
        self.assertEqual(self.client.get("/u/u_kai").status_code, 404)
        self.assertEqual(self.client.get("/u/u_nobody").status_code, 404)


# ---------------------------------------------------------------- settings

class SettingsTests(SeededTestCase):
    def test_settings_both_layouts(self):
        html = self.text(self.client.get("/settings"))
        for s in ["Notify me about", "New requests to you, and when yours is accepted", "Emails go to jdoe27@bc.edu",
                  "Accepted connections only", "Report, block and safety",
                  "Save changes", "Sign out", "Sign out of Turma?", "Discard changes?", 'data-discard="m-discard"',
                  "Delete account", "DELETE MY ACCOUNT", "any group chats you created will be permanently deleted",
                  "Notification preferences", "In-app", "Email", "Both", "Changes apply to your next notification",
                  "Safety and verification only", "Couldn’t save. ", "Connections only"]:
            self.assertIn(s, html)
        self.assertNotIn("BC students only", html)
        self.assertNotIn("Errors show", html)

    def test_save_preferences(self):
        r = self.client.post("/settings", {"notify_messages": "both", "privacy_major_minor": "connections"}, **AJAX)
        self.assertEqual(r.json(), {**r.json(), "ok": True, "toast": "Preferences saved"})
        self.jordan.refresh_from_db()
        self.assertEqual(self.jordan.notify_messages, "both")
        self.assertEqual(self.jordan.notify_connection_requests, "both")  # untouched preference
        self.assertEqual(self.jordan.privacy_major_minor, "connections")
        html = self.text(self.client.get("/settings"))
        self.assertIn('<input type="hidden" id="d-notify_messages" name="notify_messages" value="both">', html)
        self.assertIn('<input type="hidden" id="m-notify_messages" name="notify_messages" value="both">', html)

    def test_save_fails_in_fail_mode(self):
        self.client.get("/settings?fail=1")
        r = self.client.post("/settings", {"notify_messages": "both", "_err": "Couldn’t save. Try again."}, **AJAX)
        self.assertEqual(r.status_code, 503)
        self.assertFalse(r.json()["ok"])
        self.jordan.refresh_from_db()
        self.assertEqual(self.jordan.notify_messages, "in_app")

    def test_privacy_page(self):
        html = self.text(self.client.get("/settings/privacy"))
        self.assertIn("Bio &amp; interests visible to", html)
        self.assertIn('class="side-link on" href="/settings/privacy"', html)
        self.assertIn("Everyone", html)
        self.assertIn("Connections only", html)
        self.assertNotIn("BC students only", html)
        self.assertNotIn("BC only", html)
        self.client.post("/settings/privacy", {"privacy_bio_interests": "connections"})
        self.jordan.refresh_from_db()
        self.assertEqual(self.jordan.privacy_bio_interests, "connections")

    def test_verification(self):
        html = self.text(self.client.get("/settings/verification"))
        self.assertIn("Verified BC student", html)
        self.assertIn("Signed in with Google as jdoe27@bc.edu.", html)

    def test_blocked_list_and_unblock(self):
        self.assertIn("You haven’t blocked anyone.", self.text(self.client.get("/settings/blocked")))
        svc.block(self.jordan, User.objects.get(pk="u_theo"))
        html = self.text(self.client.get("/settings/blocked"))
        self.assertIn("Theo B. ’29", html)
        self.assertIn('action="/people/u_theo/unblock"', html)
        self.client.post("/people/u_theo/unblock", **AJAX)
        self.assertFalse(self.jordan.blocked.exists())

    def test_safety_report_problem(self):
        html = self.text(self.client.get("/settings/safety"))
        self.assertIn("Report a problem", html)
        self.assertIn("Send report", html)
        self.assertIn('name="target_type" value="problem"', html)
        r = self.client.post("/report", {"target_type": "problem", "reason": "Something else", "details": "Bug"}, **AJAX)
        self.assertEqual(r.json()["toast"], "Thanks. We’ll review this within 24 hours.")
        self.assertTrue(Report.objects.filter(reporter=self.jordan, target_type="problem").exists())

    def test_sign_out(self):
        self.assertRedirects(self.client.post("/signout"), "/welcome", fetch_redirect_response=False)
        self.assertRedirects(self.client.get("/settings"), "/welcome?next=/settings", fetch_redirect_response=False)

    def test_delete_account_requires_exact_confirmation(self):
        r = self.client.post("/settings/delete-account", {"confirmation": "delete"}, **AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.json()["ok"])
        self.assertEqual(r.json()["error"], "Type DELETE MY ACCOUNT to confirm.")
        # User is still present
        self.assertTrue(User.objects.filter(pk=self.jordan.pk).exists())

    def test_delete_account_success(self):
        jordan_pk = self.jordan.pk
        # Create a group chat created by jordan
        amara = User.objects.get(pk="u_amara")
        mateo = User.objects.get(pk="u_mateo")
        t_group = Thread.objects.create(kind="group", name="Sunday Run Crew", created_by=self.jordan)
        t_group.participants.add(self.jordan, amara, mateo)

        # Jordan has connections
        self.assertTrue(Connection.objects.filter(Q(from_user=self.jordan) | Q(to_user=self.jordan)).exists())

        # Submit account deletion with exact confirmation
        r = self.client.post("/settings/delete-account", {"confirmation": "DELETE MY ACCOUNT"}, **AJAX)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        self.assertEqual(r.json()["redirect"], "/welcome")
        self.assertEqual(r.json()["toast"], "Your account has been permanently deleted.")

        # User is completely deleted from the database
        self.assertFalse(User.objects.filter(pk=jordan_pk).exists())

        # Group chat created by jordan is deleted
        self.assertFalse(Thread.objects.filter(pk=t_group.pk).exists())

        # All connections involving jordan are removed
        self.assertFalse(Connection.objects.filter(Q(from_user_id=jordan_pk) | Q(to_user_id=jordan_pk)).exists())

        # Unauthenticated request to settings redirects to welcome
        self.assertRedirects(self.client.get("/settings"), "/welcome?next=/settings", fetch_redirect_response=False)

    def test_account_menu_from_profile_photo(self):
        html = self.text(self.client.get("/"))
        self.assertIn('data-open="d-account"', html)  # desktop top-right photo
        self.assertIn('data-open="m-account"', html)  # mobile Home header photo
        self.assertIn('id="d-account"', html)
        self.assertIn('id="m-account"', html)
        self.assertEqual(html.count('action="/signout"'), 2)

    @override_settings(**FAKE_GOOGLE)
    def test_sign_out_and_back_in_keeps_everything(self):
        connections = svc.connected_ids(self.jordan)
        self.assertTrue(connections)
        self.client.post("/signout")
        r = google_sign_in(self.client, self.jordan.email, name="Jordan Doe")  # same Google name as before
        self.assertRedirects(r, "/", fetch_redirect_response=False)  # Home, not onboarding
        me = User.objects.get(pk="u_jordan")
        self.assertFalse(me.needs_onboarding)
        self.assertEqual((me.name, me.major, me.bio), (self.jordan.name, self.jordan.major, self.jordan.bio))
        self.assertEqual(svc.connected_ids(me), connections)


# ---------------------------------------------------------------- onboarding

class OnboardingTests(SeededTestCase):
    def setUp(self):
        result = svc.sign_in_with_google_profile("new.student29@bc.edu", True, "bc.edu", "Casey N.")
        self.me = result.user
        self.client.force_login(self.me)

    def test_gate_and_step2(self):
        self.assertRedirects(self.client.get("/profile"), "/onboarding/year-major", fetch_redirect_response=False)
        r = self.client.get("/onboarding/year-major")
        self.assertEqual(r.status_code, 200)
        html = self.text(r)
        for s in ["Class year and major", "Home stays locked until they’re saved.", "No photo yet", "Search majors",
                  "Second major (optional)", "Minor (optional)", "Step 2 of 4 · ", "Your campus,<br>all in one place.",
                  "Every member is a verified BC student", 'class="ob-desk d-only"', 'class="m-shell no-nav"',
                  "Choose a photo"]:
            self.assertIn(s, html)
        self.assertIn('data-continue disabled>Continue', html)
        # Major, second major and minor are searchable: a combobox per field, once for mobile and once for desktop
        self.assertEqual(html.count('role="combobox"'), 6)
        self.assertNotIn("{#", html)  # no template comment leaked into the page
        self.assertNotIn("{%", html)
        for name in ("Accounting", "Global Public Health and the Common Good", "Mathematics/Computer Science", "Undeclared"):
            self.assertIn(f'data-value="{escape(name)}"', html)
        self.assertIn("No match. Try another word.", html)
        ids = re.findall(r' id="([^"]+)"', html)
        self.assertEqual(len(ids), len(set(ids)))  # mobile and desktop copies never share an id
        self.assertNotIn('name="first_name"', html)  # the name comes from Google; the wizard never asks
        self.assertNotIn('name="last_name"', html)
        self.assertNotIn('class="tabbar"', html)
        self.assertNotIn('class="snav"', html)

    def test_step2_validation_and_save(self):
        r = self.client.post("/onboarding/year-major", {"class_year": "2029", "major": "Economics", "second_major": "Economics"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Pick a different subject than your major.", self.text(r))
        r = self.client.post("/onboarding/year-major", {"class_year": "2029", "major": "Computer Science", "minor": "Economics"})
        self.assertRedirects(r, "/onboarding/interests", fetch_redirect_response=False)
        self.me.refresh_from_db()
        self.assertEqual((self.me.class_year, self.me.major, self.me.minor), ("2029", "Computer Science", "Economics"))
        self.assertEqual((self.me.first_name, self.me.last_name, self.me.name), ("Casey", "N.", "Casey N."))

    def test_step2_ignores_a_submitted_name(self):
        r = self.client.post("/onboarding/year-major", {
            "first_name": "Someone", "last_name": "Else", "name": "Someone E.",
            "class_year": "2029", "major": "Computer Science"})
        self.assertRedirects(r, "/onboarding/interests", fetch_redirect_response=False)
        self.me.refresh_from_db()
        self.assertEqual((self.me.first_name, self.me.last_name, self.me.name), ("Casey", "N.", "Casey N."))

    def test_step2_accepts_only_real_programs(self):
        ok = {"class_year": "2029", "major": "Accounting", "minor": "Data Science"}  # Data Science is a minor only
        r = self.client.post("/onboarding/year-major", ok)
        self.assertRedirects(r, "/onboarding/interests", fetch_redirect_response=False)
        self.me.refresh_from_db()
        self.assertEqual((self.me.major, self.me.minor), ("Accounting", "Data Science"))
        # A made-up or removed major is an error; an unknown minor or second major is quietly dropped
        for bad in ("Data Science", "Accounting for CPAs", "accounting", ""):
            r = self.client.post("/onboarding/year-major", {"class_year": "2029", "major": bad})
            self.assertEqual(r.status_code, 400, bad)
        r = self.client.post("/onboarding/year-major", {"class_year": "2029", "major": "Accounting", "minor": "Nursing",
                                                        "second_major": "Women's & Gender Studies"})
        self.assertRedirects(r, "/onboarding/interests", fetch_redirect_response=False)
        self.me.refresh_from_db()
        self.assertEqual((self.me.minor, self.me.second_major), ("", ""))

    def test_step2_back_signs_out_and_keeps_draft(self):
        r = self.client.post("/onboarding/year-major", {"go": "back", "class_year": "2028", "major": "Biology"})
        self.assertRedirects(r, "/welcome", fetch_redirect_response=False)
        self.assertRedirects(self.client.get("/onboarding/year-major"), "/welcome?next=/onboarding/year-major",
                             fetch_redirect_response=False)
        google_sign_in(self.client, self.me.email)
        html = self.text(self.client.get("/onboarding/year-major"))
        self.assertIn('class="chip on" data-value="2028"', html)
        self.assertIn('<input type="hidden" name="major" value="Biology" data-combo-value>', html)

    def _complete_step2(self):
        self.client.post("/onboarding/year-major", {"class_year": "2029", "major": "Computer Science"})

    @override_settings(**FAKE_GOOGLE)
    def test_returning_student_resumes_at_the_next_unfinished_step(self):
        self._complete_step2()
        self.assertRedirects(self.client.get("/"), "/onboarding/interests", fetch_redirect_response=False)
        self.assertRedirects(self.client.post("/onboarding/done"), "/onboarding/interests",
                             fetch_redirect_response=False)

        self.client.logout()
        response = google_sign_in(self.client, self.me.email, next_url="/events")
        self.assertRedirects(response, "/onboarding/interests", fetch_redirect_response=False)

        self.client.post("/onboarding/interests", {"interests": ["Music", "Running", "Coding"]})
        self.client.logout()
        response = google_sign_in(self.client, self.me.email)
        self.assertRedirects(response, "/onboarding/people", fetch_redirect_response=False)
        self.assertRedirects(self.client.post("/onboarding/done"), "/", fetch_redirect_response=False)
        self.me.refresh_from_db()
        self.assertTrue(self.me.onboarding_complete)

    def test_step3_interests(self):
        self._complete_step2()
        html = self.text(self.client.get("/onboarding/interests"))
        for s in ["Pick a few interests", "Pick 3 to 10. We’ll tune Home and connections to you.", "0 selected",
                  "Pick your interests", "Step 3 of 4 · pick 3 to 10 · we’ll suggest people",
                  "Sports &amp; fitness", "Games &amp; fandom", "Faith &amp; Spirituality", "Study Abroad", "Board Games"]:
            self.assertIn(s, html)
        self.assertNotIn("Skip for now", html)  # required now
        self.assertIn("data-interests-go disabled>Continue", html)
        for name in INTERESTS:  # every interest is offered
            self.assertIn(f'data-value="{escape(name)}"', html)
        # Back keeps unsaved answers (even fewer than 3)
        r = self.client.post("/onboarding/interests", {"go": "back", "interests": ["Running"]})
        self.assertRedirects(r, "/onboarding/year-major", fetch_redirect_response=False)
        html = self.text(self.client.get("/onboarding/interests"))
        self.assertIn("1 selected", html)
        self.assertIn('data-value="Running"', html)
        # Fewer than 3, more than 10 and Skip are all refused; nothing is saved
        for bad in (["Running", "Music"], INTERESTS[:11], []):
            r = self.client.post("/onboarding/interests", {"interests": bad})
            self.assertEqual(r.status_code, 400)
            self.assertIn("interests.", self.text(r))
        r = self.client.post("/onboarding/interests", {"go": "skip", "interests": ["Running"]})
        self.assertEqual(r.status_code, 400)
        self.me.refresh_from_db()
        self.assertEqual(self.me.interests, [])
        # Continue saves (in vocabulary order), unknown values are dropped
        r = self.client.post("/onboarding/interests", {"interests": ["Music", "Running", "Coding", "Not real"]})
        self.assertRedirects(r, "/onboarding/people", fetch_redirect_response=False)
        self.me.refresh_from_db()
        self.assertEqual(self.me.interests, ["Running", "Music", "Coding"])


    def test_step4_people_connect_and_done(self):
        self._complete_step2()
        self.client.post("/onboarding/interests", {"interests": ["Running", "Music", "Coding"]})
        r = self.client.get("/onboarding/people")
        html = self.text(r)
        for s in ["You’re in, Casey.", "People at BC who match you.", "By year", "By interest",
                  "Go to Home", "Skip, I’ll connect with people later", "+ Connect", "Step 4 of 4"]:
            self.assertIn(s, html)
        self.assertIn("’29", html)
        first = r.context["rows"][0][0].user
        self.client.post(f"/people/{first.pk}/connect", **AJAX)
        self.assertTrue(Connection.objects.filter(from_user=self.me, to_user=first).exists())
        html = self.text(self.client.get("/onboarding/people"))
        self.assertIn(f'action="/people/{first.pk}/cancel"', html)
        self.assertIn(">Pending<", html)
        self.assertEqual(self.client.get("/onboarding/people?by=interest").status_code, 200)
        r = self.client.post("/onboarding/done")
        self.assertRedirects(r, "/", fetch_redirect_response=False)
        self.me.refresh_from_db()
        self.assertTrue(self.me.onboarding_complete)
        self.assertRedirects(self.client.get("/onboarding/people"), "/", fetch_redirect_response=False)

    @override_settings(MEDIA_ROOT=tempfile.mkdtemp())
    def test_onboarding_photo(self):
        f = SimpleUploadedFile("me.png", PNG, content_type="image/png")
        r = self.client.post("/onboarding/photo", {"action": "upload", "photo": f}, **AJAX)
        self.assertTrue(r.json()["ok"])
        self.assertIn("Using your photo", r.json()["replace"]['[data-photo-row="m"]'])


# ---------------------------------------------------------------- profile activity tabs (fresh accounts)

from market import services as market_svc  # noqa: E402
from market.tests import MarketBase  # noqa: E402


class ProfileActivityTabTests(MarketBase):
    """Clubs and Marketplace tabs for new accounts (no seed): Sarah sells, Jordan and Riley browse."""

    def setUp(self):
        super().setUp()
        Connection.objects.create(from_user=self.jordan, to_user=self.sarah, status="accepted")
        self.client.force_login(self.jordan)

    def html(self, url):
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_new_account_sees_empty_states_and_no_counts(self):
        html = self.html("/profile?tab=listings")
        self.assertIn("Listings you post show up here, and stay after they sell.", html)
        self.assertIn("Listings you save show up here.", html)
        self.assertIn("Only you can see what you’ve saved.", html)
        self.assertIn("You haven’t joined a club yet.", html)
        for label in (">Events</button>", ">Clubs</button>", ">Marketplace</button>"):
            self.assertIn(label, html)

    def test_clubs_show_role_member_count_and_tab_count(self):
        from clubs import services as clubs

        mine = clubs.create_club(self.jordan, name="Chess Club", category="Games & fandom", description="Chess.")
        theirs = clubs.create_club(self.sarah, name="Film Society", category="Arts & creativity", description="Films.")
        clubs.join(self.jordan, theirs)
        clubs.join(self.riley, theirs)
        html = self.html("/profile?tab=clubs")
        self.assertIn(">Clubs · 2</button>", html)
        self.assertIn('data-href="/clubs/%s"' % mine.pk, html)
        self.assertIn('<span class="badge gold">President</span>', html)  # Chess Club
        self.assertIn("Arts &amp; creativity · 3 members", html)  # Film Society
        self.assertLess(html.index("Chess Club"), html.index("Film Society"))  # A–Z
        clubs.set_role(self.sarah, theirs, self.jordan, "officer", "Treasurer")
        self.assertIn('<span class="badge">Treasurer</span>', self.html("/profile?tab=clubs"))

    def test_own_marketplace_lists_selling_and_saved(self):
        textbook = self.make(seller=self.jordan, title="Econ textbook", price="35")
        speaker = self.make(seller=self.jordan, title="Mini speaker", price="10")
        market_svc.mark_sold(self.jordan, speaker)
        market_svc.save_listing(self.jordan, self.fridge)
        html = self.html("/profile?tab=listings")
        self.assertIn(">Marketplace · 2</button>", html)
        self.assertIn("Selling · 2", html)
        self.assertLess(html.index("Econ textbook"), html.index("Mini speaker"))  # available first
        self.assertIn('<span class="badge">Sold</span>', html)
        self.assertIn("Saved · 1", html)
        self.assertIn("$40 · Furniture · Sarah K.", html)  # saved listings name the seller
        self.assertIn(f'action="/market/{self.fridge.pk}/unsave"', html)
        self.assertNotIn(f'action="/market/{textbook.pk}/unsave"', html)
        self.client.post(f"/market/{self.fridge.pk}/unsave", HTTP_X_REQUESTED_WITH="fetch")
        self.assertIn("Listings you save show up here.", self.html("/profile?tab=listings"))

    def test_other_profile_shows_their_listings_but_never_their_saves(self):
        bike = self.make(title="Road bike")
        market_svc.mark_sold(self.sarah, bike)
        mine = self.make(seller=self.jordan, title="Econ textbook")
        market_svc.save_listing(self.sarah, mine)  # Sarah's save stays private
        html = self.html(f"/u/{self.sarah.pk}?tab=listings")
        self.assertIn(">Marketplace · 2</button>", html)
        self.assertLess(html.index("Mini-fridge"), html.index("Road bike"))  # available, then sold
        self.assertNotIn("Econ textbook", html)
        self.assertNotIn("Saved", html)
        self.assertNotIn("/unsave", html)

    def test_other_profile_empty_states(self):
        html = self.html(f"/u/{self.riley.pk}?tab=listings")  # not connected: no activity tabs
        self.assertNotIn('data-tab="d-p-listings"', html)
        Connection.objects.create(from_user=self.jordan, to_user=self.riley, status="accepted")
        html = self.html(f"/u/{self.riley.pk}?tab=listings")
        self.assertIn("Riley isn’t selling anything right now.", html)
        self.assertIn("Riley hasn’t joined any clubs.", html)

    def test_blocked_seller_listings_disappear(self):
        market_svc.save_listing(self.jordan, self.fridge)
        svc.block(self.sarah, self.jordan)
        html = self.html("/profile?tab=listings")
        self.assertNotIn("Mini-fridge", html)
