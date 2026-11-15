"""Shared static asset behavior."""

from django.test import TestCase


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
