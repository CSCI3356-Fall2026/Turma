from django.urls import path

from . import actions, views

urlpatterns = [
    path("clubs/<str:club_id>/follow", actions.follow, name="follow"),
    path("clubs/<str:club_id>/leave", actions.leave, name="leave"),
    path("clubs/<str:club_id>/alerts", actions.alerts, name="club_alerts"),
    path("clubs/<str:club_id>/message", actions.message, name="club_message"),
    path("clubs/<str:club_id>/chat", actions.chat, name="club_chat"),
    path("dev/approve/<str:club_id>", actions.dev_approve, name="dev_approve"),
    *views.urlpatterns,
]
