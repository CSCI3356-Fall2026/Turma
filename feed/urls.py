from django.urls import path

from . import actions, views

urlpatterns = [
    path("posts/<str:post_id>/like", actions.like, name="like"),
    path("posts/<str:post_id>/comment", actions.comment, name="comment"),
    *views.urlpatterns,
]
