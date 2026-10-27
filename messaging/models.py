from django.conf import settings
from django.db import models

from core.clock import now
from core.ids import thread_id


class Thread(models.Model):
    """A conversation. dm/group = connections only; market = about a listing; club = a club's
    member group chat, or (inquiry=True) a thread between a student and the club's officers."""

    KIND_CHOICES = [("dm", "Direct"), ("market", "Market"), ("club", "Club"), ("group", "Group")]
    id = models.CharField(primary_key=True, max_length=40, default=thread_id)
    kind = models.CharField(max_length=6, choices=KIND_CHOICES)
    participants = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="threads")
    listing = models.ForeignKey("market.Listing", on_delete=models.CASCADE, null=True, blank=True, related_name="threads")
    club = models.ForeignKey("clubs.Club", on_delete=models.CASCADE, null=True, blank=True, related_name="threads")
    inquiry = models.BooleanField(default=False)
    name = models.CharField(max_length=80, blank=True, default="")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_group_chat(self) -> bool:
        return self.kind == "club" and not self.inquiry


class ThreadState(models.Model):
    """Per-user read marker, mute flag and notification throttle."""

    thread = models.ForeignKey(Thread, on_delete=models.CASCADE, related_name="states")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    last_read_at = models.DateTimeField(null=True, blank=True)
    muted = models.BooleanField(default=False)
    last_notified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["thread", "user"], name="unique_thread_state")]


class Message(models.Model):
    SYSTEM_CHOICES = [("", "None"), ("sold", "Sold"), ("rating-request", "Rating request")]
    thread = models.ForeignKey(Thread, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    text = models.TextField(max_length=2000)
    system = models.CharField(max_length=16, choices=SYSTEM_CHOICES, blank=True, default="")
    rating_for = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    rated = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["created_at"]
