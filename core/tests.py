"""Shared static asset behavior."""

from django.test import TestCase, override_settings


class AssetTagTests(TestCase):
    def test_css_and_js_urls_change_when_the_file_does(self):
        """Browsers cache static files; a stale turma.js once sent photo uploads to the wrong URL."""
        from django.template import Context, Template

        html = Template("{% asset 'js/turma.js' %} {% asset 'css/turma.css' %}").render(Context())
        self.assertRegex(html, r"^/static/js/turma\.js\?v=\d+ /static/css/turma\.css\?v=\d+$")
        self.assertRegex(self.client.get("/welcome").content.decode(), r'src="/static/js/turma\.js\?v=\d+"')


class SharedPageTests(TestCase):
    def test_landing_photo_credits_remain_public(self):
        response = self.client.get("/credits")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Landing page")
        self.assertTrue(response.context["credits"])

    def test_authenticated_pages_require_sign_in(self):
        for path in ["/", "/messages", "/connections", "/profile", "/settings"]:
            with self.subTest(path=path):
                self.assertRedirects(self.client.get(path), f"/welcome?next={path}",
                                     fetch_redirect_response=False)


class RunserverMigratesTests(TestCase):
    """`manage.py runserver` brings a teammate's database up to date before starting."""

    def test_project_runserver_is_used(self):
        from django.core.management import get_commands
        self.assertEqual(get_commands()["runserver"], "core")

    def test_applies_pending_migrations(self):
        from io import StringIO
        from unittest import mock

        from core.management.commands import runserver
        cmd = runserver.Command(stdout=StringIO())
        with mock.patch.object(runserver, "pending_migrations", return_value=["clubs.0004"]), \
                mock.patch.object(runserver, "call_command") as migrate:
            cmd.apply_migrations()
        migrate.assert_called_once_with("migrate", interactive=False, verbosity=1)
        self.assertIn("Applying 1 new migration", cmd.stdout.getvalue())

    def test_does_nothing_when_up_to_date(self):
        from io import StringIO
        from unittest import mock

        from core.management.commands import runserver
        cmd = runserver.Command(stdout=StringIO())
        with mock.patch.object(runserver, "call_command") as migrate:
            cmd.apply_migrations()   # the test database is fully migrated
        migrate.assert_not_called()


@override_settings(CRON_SECRET="s3cret")
class CronNotificationsTests(TestCase):
    """The scheduler's only way to run send_notification_emails in production (Vercel has no timers)."""

    URL = "/internal/cron/notifications"

    def test_refuses_without_the_secret(self):
        from accounts.models import EmailLog

        row = EmailLog.objects.create(to="a@bc.edu", subject="Hi")
        for headers in ({}, {"HTTP_AUTHORIZATION": "Bearer wrong"}):
            with self.subTest(headers=headers):
                self.assertEqual(self.client.post(self.URL, **headers).status_code, 401)
        with self.settings(CRON_SECRET=""):  # unset secret must not mean "open"
            self.assertEqual(self.client.post(self.URL, HTTP_AUTHORIZATION="Bearer ").status_code, 401)
        row.refresh_from_db()
        self.assertEqual(row.status, EmailLog.PENDING)

    def test_sends_pending_emails_with_the_secret(self):
        from django.core import mail
        from accounts.models import EmailLog

        row = EmailLog.objects.create(to="a@bc.edu", subject="Hi")
        for method in (self.client.get, self.client.post):  # Vercel Cron GETs, GitHub Actions POSTs
            with self.subTest(method=method.__name__):
                response = method(self.URL, HTTP_AUTHORIZATION="Bearer s3cret")
                self.assertEqual(response.status_code, 200)
        row.refresh_from_db()
        self.assertEqual(row.status, EmailLog.SENT)
        self.assertEqual(len(mail.outbox), 1)
