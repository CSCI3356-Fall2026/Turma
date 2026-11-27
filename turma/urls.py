"""Turma URL map. Each app owns its routes (actions first, then pages)."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("accounts.urls")),
    path("", include("messaging.urls")),
    path("", include("clubs.urls")),
    path("", include("market.urls")),
    path("", include("core.urls")),
    path("", include("events.urls")),
    path("", include("feed.urls")),  # Home "/" last
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler404 = "core.views.not_found"
