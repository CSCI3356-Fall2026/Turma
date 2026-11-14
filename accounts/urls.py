from django.urls import path

from . import actions, views

urlpatterns = [
    # Landing page + Sign in with Google
    path("welcome", actions.welcome, name="welcome"),
    path("welcome/blocked", actions.welcome_blocked, name="welcome_blocked"),
    path("auth/google/login", actions.google_login, name="google_login"),
    path("auth/google/callback", actions.google_callback, name="google_callback"),
    path("signout", actions.signout, name="signout"),
    path("dev/login/<str:user_id>", actions.dev_login, name="dev_login_as"),
    path("dev/login", actions.dev_login, name="dev_login"),
    path("settings/delete-account", actions.delete_account, name="delete_account"),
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
    path("notifications/read-all", actions.notifications_read_all, name="notifications_read_all"),
    path("notifications/<int:notification_id>/open", actions.notification_open, name="notification_open"),
    # Pages
    *views.urlpatterns,
]
