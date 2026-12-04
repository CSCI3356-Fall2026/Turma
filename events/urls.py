"""Event actions (POST only) first, then the pages from events/views.py (/events, /events/<id>).
Actions come first so /events/create etc. never reach the event page route."""

from django.urls import path

from . import actions, views, discover

urlpatterns = [
    path("events/discover", discover.discover_events, name="event_discover"),
    path("events/create", actions.create, name="event_create"),
    path("events/<str:event_id>/edit", views.edit_event, name="event_edit"),  # GET form, POST actions.edit
    path("events/<str:event_id>/delete", actions.delete, name="event_delete"),
    path("events/<str:event_id>/rsvp", actions.rsvp, name="event_rsvp"),
    path("events/<str:event_id>/rsvp/cancel", actions.cancel_rsvp, name="event_rsvp_cancel"),
    *views.urlpatterns,
]
