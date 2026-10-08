from django.conf import settings
from django.db import models

from core.clock import now
from core.ids import post_id


class Post(models.Model):
    """The one post component (.club-post) on Home and club pages."""

    id = models.CharField(primary_key=True, max_length=40, default=post_id)
    author_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="posts")
    author_club = models.ForeignKey("clubs.Club", on_delete=models.CASCADE, null=True, blank=True, related_name="authored_posts")
    club = models.ForeignKey("clubs.Club", on_delete=models.CASCADE, null=True, blank=True, related_name="posts")  # club page it shows on
    body = models.TextField(max_length=2000, blank=True, default="")
    link = models.URLField(blank=True, default="")
    media_gradient = models.CharField(max_length=3, blank=True, default="")
    media_icon = models.CharField(max_length=20, blank=True, default="")
    media_file = models.FileField(upload_to="posts/", blank=True)
    interest_tags = models.JSONField(default=list, blank=True)
    club_tags = models.ManyToManyField("clubs.Club", blank=True, related_name="tagged_posts")
    event = models.ForeignKey("events.Event", on_delete=models.SET_NULL, null=True, blank=True, related_name="posts")
    officer_post = models.BooleanField(default=False)
    pinned = models.BooleanField(default=False)
    announcement = models.BooleanField(default=False)
    feed_hidden = models.BooleanField(default=False)  # club-page-only duplicate of a Home post
    liked_by = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="liked_posts")
    like_count_base = models.PositiveIntegerField(default=0)
    comment_count_base = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_club_author(self) -> bool:
        return self.author_club_id is not None

    @property
    def author_name(self) -> str:
        return self.author_club.name if self.author_club_id else self.author_user.name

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
        """Uploaded image, else (for posts with a picture) the photo of what the post is about."""
        from core.seed_images import POST_PHOTOS, seed_image

        if self.media_file:
            return self.media_file.url
        if not self.media_gradient:
            return ""
        if self.pk in POST_PHOTOS:
            return seed_image(*POST_PHOTOS[self.pk])
        if self.event_id:
            url = self.event.photo_url
            if url:
                return url
        club_id = self.author_club_id or self.club_id
        return seed_image("clubs", club_id) if club_id else ""


class PostComment(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    text = models.CharField(max_length=500)
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["created_at"]
