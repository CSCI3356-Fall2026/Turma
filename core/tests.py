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
