"""The public landing page (/welcome) and the not-a-BC-account page (/welcome/blocked)."""

from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import TestCase

from accounts.landing import PHOTO_CREDITS
from accounts.models import User


class LandingPageTests(TestCase):
    def setUp(self) -> None:
        call_command("seed", stdout=open("/dev/null", "w"))

    def test_sections_and_copy(self) -> None:
        r = self.client.get("/welcome")
        self.assertEqual(r.status_code, 200)
        for text in [
            "Your campus, all in one place.",
            "Find your BC in a minute.",
            "Continue with your BC Google account",
            "Restricted to @bc.edu addresses.",
            "Everything happening at BC, in one place",
            "Set up in about a minute",
            "Built for trust from the first tap",
            "Run your club where your members already are",
            "Questions, answered",
            "is not affiliated with or endorsed by Boston College",
        ]:
            self.assertContains(r, text)
        self.assertContains(r, "<h1", count=1)  # exactly one page heading

    def test_photos_exist_and_are_credited(self) -> None:
        r = self.client.get("/welcome")
        folder = Path(settings.BASE_DIR) / "static" / "img" / "landing"
        for c in PHOTO_CREDITS:
            self.assertTrue((folder / c["file"]).exists(), c["file"])
            self.assertContains(r, c["artist"])

    def test_no_google_sign_in_code_yet(self) -> None:
        r = self.client.get("/welcome")
        self.assertNotContains(r, "accounts.google.com")
        self.assertContains(r, "Google sign-in isn’t connected yet")

    def test_dev_sign_in_paths(self) -> None:
        r = self.client.post("/welcome/dev", {"email": "alex.m@gmail.com"})
        self.assertRedirects(r, "/welcome/blocked", fetch_redirect_response=False)
        r = self.client.get("/welcome/blocked")
        self.assertContains(r, "alex.m@gmail.com")
        self.assertContains(r, "Try a different Google account")
        self.assertFalse(User.objects.filter(email="alex.m@gmail.com").exists())
        r = self.client.post("/welcome/dev", {"email": "jdoe27@bc.edu"})
        self.assertRedirects(r, "/", fetch_redirect_response=False)

    def test_blocked_page_needs_an_email(self) -> None:
        self.assertRedirects(self.client.get("/welcome/blocked"), "/welcome", fetch_redirect_response=False)

    def test_signed_in_users_skip_the_landing_page(self) -> None:
        self.client.force_login(User.objects.get(pk="u_jordan"))
        self.assertRedirects(self.client.get("/welcome"), "/", fetch_redirect_response=False)
