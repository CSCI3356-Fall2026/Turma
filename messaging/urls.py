from django.urls import path

from . import actions, views

urlpatterns = [
    path("people/<str:user_id>/dm", actions.dm, name="dm"),
    *views.urlpatterns,
]
