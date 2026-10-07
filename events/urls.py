from django.urls import path

from . import actions, views

urlpatterns = [
    path("events/<str:event_id>/rsvp", actions.rsvp, name="rsvp"),
    path("events/<str:event_id>/interested", actions.interested, name="interested"),
    path("events/<str:event_id>/comment", actions.comment, name="event_comment"),
    path("events/<str:event_id>/event.ics", actions.ics, name="event_ics"),
    path("events/<str:event_id>/rsvps.csv", actions.rsvps_csv, name="rsvps_csv"),
    path("calendar.ics", actions.calendar_ics, name="calendar_ics"),
    *views.urlpatterns,
]
