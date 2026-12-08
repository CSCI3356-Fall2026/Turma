"""Shared error page, landing photo attribution, uploaded-file (media) serving and the cron hook."""
import hmac
import io
import mimetypes

from django.conf import settings
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.http import Http404, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.shortcuts import render
from django.urls import path
from accounts.landing import PHOTO_CREDITS


def not_found(request, exception=None):
    return render(request, "404.html", status=404)


def credits(request):
    return render(request, "core/credits.html", {"groups": [("Landing page", PHOTO_CREDITS)], "credits": PHOTO_CREDITS})


def media(request, name):
    """Serve an uploaded file from whichever storage holds it (the database in production, media/
    locally). Only images are shown inline; anything else downloads, so an upload can't run as a page."""
    if ".." in name.split("/") or not default_storage.exists(name):
        raise Http404
    with default_storage.open(name) as f:
        data = f.read()
    ctype = mimetypes.guess_type(name)[0] or ""
    if ctype.startswith("image/") and ctype != "image/svg+xml":
        resp = HttpResponse(data, content_type=ctype)
    else:
        resp = HttpResponse(data, content_type="application/octet-stream")
        resp["Content-Disposition"] = "attachment"
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Content-Security-Policy"] = "default-src 'none'; sandbox"
    resp["Cache-Control"] = "public, max-age=3600"
    return resp


@csrf_exempt
@require_http_methods(["GET", "POST"])  # Vercel Cron sends GET; the GitHub Actions schedule POSTs
def cron_notifications(request):
    """Run `send_notification_emails` for a scheduler that can only make HTTP requests.
    Needs `Authorization: Bearer $CRON_SECRET`; with no CRON_SECRET set, it refuses everyone."""
    secret = settings.CRON_SECRET
    if not secret or not hmac.compare_digest(request.headers.get("Authorization", ""), f"Bearer {secret}"):
        return HttpResponse("Unauthorized", status=401, content_type="text/plain")
    out = io.StringIO()
    call_command("send_notification_emails", stdout=out, stderr=out)
    return HttpResponse(out.getvalue(), content_type="text/plain")


urlpatterns = [
    path("credits", credits, name="credits"),
    path("internal/cron/notifications", cron_notifications, name="cron_notifications"),
]
