"""Analytics pages: /dashboard (yours) and, in Step 8, /clubs/<id>/insights (officers). No models
of its own: it reads the other apps' data (see analytics/periods.py for time ranges)."""

from . import views

urlpatterns = [*views.urlpatterns]
