from django.conf import settings
from django.db import models

from core.clock import now
from core.ids import post_id


class Post(models.Model):
    """A student-authored post on the homepage feed."""

    id = models.CharField(primary_key=True, max_length=40, default=post_id)
    author_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="posts")
    body = models.TextField(max_length=2000, blank=True, default="")
    link = models.URLField(blank=True, default="")
    media_gradient = models.CharField(max_length=3, blank=True, default="")
    media_icon = models.CharField(max_length=20, blank=True, default="")
    media_file = models.FileField(upload_to="posts/", blank=True)
    interest_tags = models.JSONField(default=list, blank=True)
    liked_by = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="liked_posts")
    like_count_base = models.PositiveIntegerField(default=0)
    comment_count_base = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["-created_at"]

    @property
    def author_name(self) -> str:
        return self.author_user.name

    @property
    def like_count(self) -> int:
        return self.like_count_base + self.liked_by.count()

    @property
    def comment_count(self) -> int:
        return self.comment_count_base + self.comments.count()

    @property
    def has_media(self) -> bool:
        return bool(self.media_gradient or self.media_file)

    @property
    def media_url(self) -> str:
        return self.media_file.url if self.media_file else ""


class PostComment(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    text = models.CharField(max_length=500)
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["created_at"]
