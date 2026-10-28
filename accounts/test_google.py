"""Sign in with Google (accounts/google.py + the google_login / google_callback views).

Google is simulated (accounts/testing.py), so these run without the internet.
"""

from unittest import mock
from urllib.parse import parse_qs, urlparse

from django.core.management import call_command
from django.test import TestCase, override_settings

from accounts import google
from accounts.models import User
from accounts.testing import FAKE_GOOGLE, claims_for, google_sign_in


@override_settings(**FAKE_GOOGLE)
class GoogleSignInTests(TestCase):
    def setUp(self) -> None:
        call_command("seed", stdout=open("/dev/null", "w"))

    # ---------------- step 1: the link to Google

    def test_login_redirects_to_google_with_safety_values(self) -> None:
        r = self.client.get("/auth/google/login")
        url = urlparse(r["Location"])
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.assertEqual(f"{url.scheme}://{url.netloc}{url.path}", google.AUTH_URL)
        self.assertEqual(q["client_id"], FAKE_GOOGLE["GOOGLE_CLIENT_ID"])
        self.assertEqual(q["redirect_uri"], "http://testserver/auth/google/callback")
        self.assertEqual(q["scope"], "openid email profile")
        self.assertEqual(q["hd"], "bc.edu")
        self.assertEqual(q["state"], self.client.session[google.SESSION_STATE])
        self.assertEqual(q["nonce"], self.client.session[google.SESSION_NONCE])
        self.assertNotIn("client_secret", r["Location"])  # the secret never leaves the server

    def test_state_and_nonce_are_new_each_time(self) -> None:
        a = parse_qs(urlparse(self.client.get("/auth/google/login")["Location"]).query)["state"][0]
        b = parse_qs(urlparse(self.client.get("/auth/google/login")["Location"]).query)["state"][0]
        self.assertNotEqual(a, b)

    # ---------------- outcomes

    def test_new_bc_student_goes_to_onboarding(self) -> None:
        r = google_sign_in(self.client, "riley.nguyen@bc.edu", name="Riley Nguyen")
        self.assertRedirects(r, "/onboarding/year-major", fetch_redirect_response=False)
        user = User.objects.get(email="riley.nguyen@bc.edu")
        self.assertEqual(user.name, "Riley N.")
        self.assertEqual((user.first_name, user.last_name), ("Riley", "Nguyen"))  # captured from Google
        self.assertTrue(user.needs_onboarding)

    def test_google_given_and_family_names_win_over_the_full_name(self) -> None:
        google_sign_in(self.client, "mary.ann@bc.edu", name="Mary Ann Smith-Jones",
                       given_name="Mary Ann", family_name="Smith-Jones")
        user = User.objects.get(email="mary.ann@bc.edu")
        self.assertEqual((user.first_name, user.last_name), ("Mary Ann", "Smith-Jones"))
        self.assertEqual((user.name, user.initials), ("Mary Ann S.", "MS"))

    def test_name_follows_the_google_account_at_every_sign_in(self) -> None:
        google_sign_in(self.client, "jdoe27@bc.edu", name="Jordan Doe")
        user = User.objects.get(email="jdoe27@bc.edu")
        self.assertEqual((user.first_name, user.last_name, user.name, user.initials), ("Jordan", "Doe", "Jordan D.", "JD"))

    def test_returning_student_goes_home_or_where_they_were_going(self) -> None:
        r = google_sign_in(self.client, "jdoe27@bc.edu")
        self.assertRedirects(r, "/", fetch_redirect_response=False)
        self.client.logout()
        r = google_sign_in(self.client, "jdoe27@bc.edu", next_url="/events")
        self.assertRedirects(r, "/events", fetch_redirect_response=False)

    def test_gmail_is_blocked_and_nothing_is_stored(self) -> None:
        before = User.objects.count()
        r = google_sign_in(self.client, "alex.m@gmail.com")
        self.assertRedirects(r, "/welcome/blocked", fetch_redirect_response=False)
        self.assertEqual(User.objects.count(), before)
        self.assertContains(self.client.get("/welcome/blocked"), "alex.m@gmail.com")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_unverified_or_wrong_domain_claims_are_blocked(self) -> None:
        for overrides in ({"verified": False}, {"hd": ""}, {"hd": "gmail.com"}):
            self.client.logout()
            r = google_sign_in(self.client, "someone@bc.edu", **overrides)
            self.assertRedirects(r, "/welcome/blocked", fetch_redirect_response=False, msg_prefix=str(overrides))
        self.assertFalse(User.objects.filter(email="someone@bc.edu").exists())

    def test_cancelling_on_google_returns_quietly(self) -> None:
        self.client.get("/auth/google/login")
        r = self.client.get("/auth/google/callback", {"error": "access_denied"})
        self.assertRedirects(r, "/welcome", fetch_redirect_response=False)
        self.assertNotContains(self.client.get("/welcome"), "Couldn’t reach Google")

    def test_forged_state_is_rejected(self) -> None:
        self.client.get("/auth/google/login")
        with mock.patch("accounts.google.exchange_code") as exchange:
            r = self.client.get("/auth/google/callback", {"code": "x", "state": "not-the-real-state"})
        self.assertRedirects(r, "/welcome", fetch_redirect_response=False)
        exchange.assert_not_called()
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_callback_without_starting_login_is_rejected(self) -> None:
        r = self.client.get("/auth/google/callback", {"code": "x", "state": "anything"})
        self.assertRedirects(r, "/welcome", fetch_redirect_response=False)

    def test_replayed_token_with_wrong_nonce_is_rejected(self) -> None:
        r = self.client.get("/auth/google/login")
        state = parse_qs(urlparse(r["Location"]).query)["state"][0]
        stolen = claims_for("jdoe27@bc.edu") | {"nonce": "from-another-sign-in"}
        with mock.patch("accounts.google.exchange_code", return_value="tok"), \
             mock.patch("accounts.google.id_token.verify_oauth2_token", return_value=stolen):
            r = self.client.get("/auth/google/callback", {"code": "x", "state": state})
        self.assertRedirects(r, "/welcome", fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_google_unreachable_shows_the_error_banner(self) -> None:
        r = self.client.get("/auth/google/login")
        state = parse_qs(urlparse(r["Location"]).query)["state"][0]
        with mock.patch("accounts.google.requests.post", side_effect=google.requests.ConnectionError):
            r = self.client.get("/auth/google/callback", {"code": "x", "state": state})
        self.assertRedirects(r, "/welcome", fetch_redirect_response=False)
        self.assertContains(self.client.get("/welcome"), "Couldn’t reach Google. Check your connection and try again.")

    @override_settings(GOOGLE_CLIENT_ID="", GOOGLE_CLIENT_SECRET="")
    def test_missing_credentials_say_so_instead_of_blaming_the_network(self) -> None:
        r = self.client.get("/auth/google/login")
        self.assertRedirects(r, "/welcome", fetch_redirect_response=False)
        page = self.client.get("/welcome")
        self.assertContains(page, "Google sign-in isn’t set up on this server")
        self.assertNotContains(page, "Couldn’t reach Google")

    def test_invalid_token_signature_is_rejected(self) -> None:
        r = self.client.get("/auth/google/login")
        state = parse_qs(urlparse(r["Location"]).query)["state"][0]
        with mock.patch("accounts.google.exchange_code", return_value="tok"), \
             mock.patch("accounts.google.id_token.verify_oauth2_token", side_effect=ValueError("bad signature")):
            r = self.client.get("/auth/google/callback", {"code": "x", "state": state})
        self.assertRedirects(r, "/welcome", fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_state_can_only_be_used_once(self) -> None:
        google_sign_in(self.client, "jdoe27@bc.edu")
        self.client.logout()
        with mock.patch("accounts.google.exchange_code") as exchange:
            self.client.get("/auth/google/callback", {"code": "x", "state": "anything"})
        exchange.assert_not_called()
