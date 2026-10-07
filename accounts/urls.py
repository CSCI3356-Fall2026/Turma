from django.urls import path

from . import actions, views

urlpatterns = [
    # Sign-in placeholder (the designed landing page + Google auth live on landing-page-v1)
    path("welcome", actions.welcome, name="welcome"),
    path("welcome/dev", actions.welcome_dev, name="welcome_dev"),
    path("welcome/blocked", actions.welcome_blocked, name="welcome_blocked"),
    path("signout", actions.signout, name="signout"),
    # Shared actions
    path("people/<str:user_id>/connect", actions.connect, name="connect"),
    path("people/<str:user_id>/accept", actions.accept_from, name="accept_from"),
    path("people/<str:user_id>/decline", actions.decline_from, name="decline_from"),
    path("people/<str:user_id>/cancel", actions.cancel_to, name="cancel_to"),
    path("people/<str:user_id>/remove", actions.remove, name="remove_connection"),
    path("people/<str:user_id>/block", actions.block, name="block"),
    path("people/<str:user_id>/unblock", actions.unblock, name="unblock"),
    path("connections/<int:connection_id>/accept", actions.accept, name="accept"),
    path("connections/<int:connection_id>/decline", actions.decline, name="decline"),
    path("connections/<int:connection_id>/cancel", actions.cancel, name="cancel"),
    path("report", actions.report, name="report"),
    path("notifications/seen", actions.notifications_seen, name="notifications_seen"),
    path("notifications/<int:notification_id>/open", actions.notification_open, name="notification_open"),
    # Pages
    *views.urlpatterns,
]
