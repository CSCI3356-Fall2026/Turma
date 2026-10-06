"""
URL configuration for csse project (Turma).

Every page is a Django URL now; the old JavaScript hash router (#/home, #/events...) is gone.
"""

from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("turma.urls")),
]
