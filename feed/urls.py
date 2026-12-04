"""Home ("/"). Student posts were retired from the interface; see feed/views.py."""

from . import views

urlpatterns = [*views.urlpatterns]
