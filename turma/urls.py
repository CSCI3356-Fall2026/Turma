"""Turma URL map. Each app owns its routes (actions first, then pages)."""

from django.contrib import admin
from django.urls import include, path

from core.views import media

urlpatterns = [
    path("admin/", admin.site.urls),
    path("media/<path:name>", media, name="media"),  # uploads, in production and locally
    path("", include("accounts.urls")),
    path("", include("messaging.urls")),
    path("", include("analytics.urls")),  # before clubs: /clubs/<id>/insights
    path("", include("clubs.urls")),
    path("", include("market.urls")),
    path("", include("core.urls")),
    path("", include("events.urls")),
    path("", include("feed.urls")),  # Home "/" last
]

handler404 = "core.views.not_found"
