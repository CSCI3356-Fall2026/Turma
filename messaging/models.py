from django.conf import settings
from django.db import models

from core.clock import now
from core.ids import thread_id


class Thread(models.Model):
    """A direct or group conversation between students."""

    KIND_CHOICES = [("dm", "Direct"), ("group", "Group")]
    id = models.CharField(primary_key=True, max_length=40, default=thread_id)
    kind = models.CharField(max_length=6, choices=KIND_CHOICES)
    participants = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="threads")
    name = models.CharField(max_length=80, blank=True, default="")
    # Retain legitimate DM history after removing a connection, but never expose
    # a thread that has not been opened between accepted connections.
    connection_established = models.BooleanField(default=False)
    # Direct chats only: the two student IDs, sorted ("u_a|u_b"). Unique, so two students who start a
    # chat at the same moment share one conversation instead of creating two. Null for group chats.
    dm_key = models.CharField(max_length=90, null=True, blank=True, unique=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_group_chat(self) -> bool:
        return self.kind == "group"


class ThreadState(models.Model):
    """Per-user read marker, mute flag and notification throttles."""

    thread = models.ForeignKey(Thread, on_delete=models.CASCADE, related_name="states")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    last_read_at = models.DateTimeField(null=True, blank=True)
    muted = models.BooleanField(default=False)
    last_notified_at = models.DateTimeField(null=True, blank=True)  # last in-app notification
    # Newest message already covered by a "You have N new messages" email, so none is emailed twice.
    last_emailed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["thread", "user"], name="unique_thread_state")]


class Message(models.Model):
    # Historical message metadata stays for upgrades; the UI renders these as plain text.
    SYSTEM_CHOICES = [("", "None"), ("sold", "Sold"), ("rating-request", "Rating request"), ("left", "Left the group")]
    thread = models.ForeignKey(Thread, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    text = models.TextField(max_length=2000)
    system = models.CharField(max_length=16, choices=SYSTEM_CHOICES, blank=True, default="")
    rating_for = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    rated = models.BooleanField(default=False)
    # The listing this message is about ("Message seller"). The chat stays the pair's one DM; the
    # thread shows an "About: <listing>" card above it. Deleting the listing keeps the message.
    listing = models.ForeignKey("market.Listing", on_delete=models.SET_NULL, null=True, blank=True, related_name="messages")
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["created_at"]
