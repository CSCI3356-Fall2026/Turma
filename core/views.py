"""Shared error page, landing photo attribution and uploaded-file (media) serving."""
import mimetypes

from django.core.files.storage import default_storage
from django.http import Http404, HttpResponse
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


urlpatterns = [path("credits", credits, name="credits")]
