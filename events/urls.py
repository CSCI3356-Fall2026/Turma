"""Event actions (POST only). Event pages (/events, /events/new, /events/<id>) are added by the
events frontend."""

from django.urls import path

from . import actions

urlpatterns = [
    path("events/create", actions.create, name="event_create"),
    path("events/<str:event_id>/edit", actions.edit, name="event_edit"),
    path("events/<str:event_id>/delete", actions.delete, name="event_delete"),
    path("events/<str:event_id>/rsvp", actions.rsvp, name="event_rsvp"),
    path("events/<str:event_id>/rsvp/cancel", actions.cancel_rsvp, name="event_rsvp_cancel"),
]
