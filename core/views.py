"""Shared error page and landing photo attribution."""
from django.shortcuts import render
from django.urls import path
from accounts.landing import PHOTO_CREDITS


def not_found(request, exception=None):
    return render(request, "404.html", status=404)


def credits(request):
    return render(request, "core/credits.html", {"groups": [("Landing page", PHOTO_CREDITS)], "credits": PHOTO_CREDITS})


urlpatterns = [path("credits", credits, name="credits")]
