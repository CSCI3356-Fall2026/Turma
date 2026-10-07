from django.urls import path

from . import actions, views

urlpatterns = [
    path("market/<str:listing_id>/save", actions.save, name="save_listing"),
    path("market/<str:listing_id>/connect", actions.connect, name="listing_connect"),
    path("market/<str:listing_id>/message", actions.message, name="listing_message"),
    *views.urlpatterns,
]
