"""The /dev/login shortcut signs in without Google, so it must only work for local development."""

from django.test import TestCase, override_settings

from accounts.models import User


@override_settings(DEBUG=True)
class DevLoginTests(TestCase):
    def setUp(self):
        self.jordan = User.objects.create(id="u_jordan", username="jordan@bc.edu", email="jordan@bc.edu",
                                          name="Jordan D.", class_year="2027", major="Computer Science",
                                          onboarding_complete=True)
        self.sam = User.objects.create(id="u_sam", username="sam@bc.edu", email="sam@bc.edu", name="Sam K.",
                                       class_year="2028", major="Economics", onboarding_complete=True)

    def signed_in_as(self):
        return self.client.session.get("_auth_user_id")

    def test_signs_in_when_signed_out_on_localhost(self):
        r = self.client.get("/dev/login", HTTP_HOST="localhost:8000")
        self.assertRedirects(r, "/clubs", fetch_redirect_response=False)
        self.assertEqual(self.signed_in_as(), "u_jordan")

    def test_signs_in_as_another_seeded_student(self):
        self.client.get("/dev/login/u_sam", HTTP_HOST="127.0.0.1:8000")
        self.assertEqual(self.signed_in_as(), "u_sam")

    @override_settings(DEBUG=False)
    def test_off_outside_debug(self):
        r = self.client.get("/dev/login", HTTP_HOST="localhost")
        self.assertEqual(r.status_code, 404)
        self.assertIsNone(self.signed_in_as())

    def test_off_for_other_hosts(self):
        r = self.client.get("/dev/login", HTTP_HOST="testserver")
        self.assertEqual(r.status_code, 404)
        self.assertIsNone(self.signed_in_as())

    def test_off_for_requests_from_other_machines(self):
        r = self.client.get("/dev/login", HTTP_HOST="localhost", REMOTE_ADDR="10.0.0.5")
        self.assertEqual(r.status_code, 404)

    def test_never_for_staff(self):
        User.objects.create(id="u_admin", username="admin@bc.edu", email="admin@bc.edu", name="Admin A.",
                            is_staff=True, is_superuser=True)
        r = self.client.get("/dev/login/u_admin", HTTP_HOST="localhost")
        self.assertEqual(r.status_code, 404)
        self.assertIsNone(self.signed_in_as())
