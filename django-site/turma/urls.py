from django.urls import path
from . import views

urlpatterns = [
    # Home feed + posts
    path("", views.home, name="home"),
    path("post/new/", views.PostCreateView.as_view(), name="post-create"),
    path("post/<int:pk>/edit/", views.PostUpdateView.as_view(), name="post-update"),
    path("post/<int:pk>/delete/", views.PostDeleteView.as_view(), name="post-delete"),
    path("post/<int:pk>/like/", views.post_like, name="post-like"),

    # Events
    path("events/", views.events, name="events"),
    path("events/all/", views.events_all, name="events-all"),
    path("events/new/", views.EventCreateView.as_view(), name="event-create"),
    path("events/<int:pk>/", views.event_detail, name="event-detail"),
    path("events/<int:pk>/edit/", views.EventUpdateView.as_view(), name="event-update"),
    path("events/<int:pk>/delete/", views.EventDeleteView.as_view(), name="event-delete"),
    path("events/<int:pk>/rsvp/", views.event_rsvp, name="event-rsvp"),
    path("events/<int:pk>/comment/", views.event_comment, name="event-comment"),
    path("events/<int:pk>/calendar.ics", views.event_ics, name="event-ics"),

    # Calendar
    path("calendar/", views.calendar_view, name="calendar"),
    path("calendar.ics", views.calendar_ics, name="calendar-ics"),

    # Clubs
    path("clubs/", views.clubs, name="clubs"),
    path("clubs/new/", views.ClubCreateView.as_view(), name="club-create"),
    path("clubs/officer/", views.club_officer, name="club-officer-home"),
    path("clubs/<int:pk>/", views.club_detail, name="club-detail"),
    path("clubs/<int:pk>/edit/", views.ClubUpdateView.as_view(), name="club-update"),
    path("clubs/<int:pk>/follow/", views.club_follow, name="club-follow"),
    path("clubs/<int:pk>/message/", views.club_message, name="club-message"),
    path("clubs/<int:pk>/officer/", views.club_officer, name="club-officer"),

    # Marketplace
    path("market/", views.market, name="market"),
    path("market/saved/", views.market, {"saved": True}, name="market-saved"),
    path("market/new/", views.ListingCreateView.as_view(), name="listing-create"),
    path("market/<int:pk>/", views.listing_detail, name="listing-detail"),
    path("market/<int:pk>/edit/", views.ListingUpdateView.as_view(), name="listing-update"),
    path("market/<int:pk>/delete/", views.ListingDeleteView.as_view(), name="listing-delete"),
    path("market/<int:pk>/save/", views.listing_save, name="listing-save"),
    path("market/<int:pk>/sold/", views.listing_sold, name="listing-sold"),
    path("market/<int:pk>/message/", views.listing_message, name="listing-message"),
    path("report/", views.report, name="report"),

    # Messages + connections
    path("messages/", views.messages_inbox, name="messages"),
    path("messages/new/", views.chat_create, name="chat-create"),
    path("messages/<int:pk>/", views.thread_detail, name="thread-detail"),
    path("connections/", views.connections, name="connections"),
    path("connections/request/<int:pk>/", views.connection_request, name="connection-request"),
    path("connections/<int:pk>/<str:action>/", views.connection_respond, name="connection-respond"),
    path("connections/remove/<int:pk>/", views.connection_remove, name="connection-remove"),
    path("notifications/read/", views.notifications_read, name="notifications-read"),

    # Profile + settings
    path("profile/", views.profile, name="profile"),
    path("profile/edit/", views.ProfileUpdateView.as_view(), name="profile-update"),
    path("students/<int:pk>/", views.student_detail, name="student-detail"),
    path("settings/", views.settings_view, name="settings"),
    path("search/", views.search, name="search"),

    # Onboarding
    path("welcome/", views.onboarding, {"step": 1}, name="onboarding-start"),
    path("welcome/blocked/", views.onboarding_blocked, name="onboarding-blocked"),
    path("welcome/<int:step>/", views.onboarding, name="onboarding"),
]
