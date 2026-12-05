"""Analytics pages: /dashboard (yours) and /clubs/<id>/insights (officers). No models of its own:
it reads the other apps' data (see analytics/periods.py for time ranges). Included before clubs'
URLs so /clubs/<id>/insights isn't taken for a club page."""

from . import views

urlpatterns = [*views.urlpatterns]
