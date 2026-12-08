from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models
from django.db.models.functions import Greatest, Least

from core.clock import now
from core.fmt import class_year_short, name_with_year
from core.ids import user_id

COLOR_CHOICES = [("", "Maroon"), ("c2", "Blue"), ("c3", "Green"), ("c4", "Bronze"), ("c5", "Violet")]
GRADIENT_CHOICES = [(f"g{i}", f"g{i}") for i in range(1, 7)]
VISIBILITY_CHOICES = [("everyone", "Everyone"), ("connections", "Connections only")]
CLASS_YEAR_CHOICES = [(y, y) for y in ["2026", "2027", "2028", "2029", "Grad"]]
IN_APP, EMAIL, BOTH = "in_app", "email", "both"
CHANNEL_CHOICES = [(IN_APP, "In-app"), (EMAIL, "Email"), (BOTH, "Both")]


class TurmaUserManager(UserManager):
    pass


class User(AbstractUser):
    """A verified BC student. Sign-in is Google OAuth restricted to @bc.edu (spec §1)."""

    id = models.CharField(primary_key=True, max_length=40, default=user_id)
    name = models.CharField(max_length=80)  # "Jordan D." (first name + last initial)
    initials = models.CharField(max_length=3)
    color = models.CharField(max_length=3, choices=COLOR_CHOICES, blank=True, default="")
    gradient = models.CharField(max_length=3, choices=GRADIENT_CHOICES, default="g1")
    photo = models.FileField(upload_to="avatars/", blank=True)
    google_photo_url = models.URLField(blank=True)
    use_google_photo = models.BooleanField(default=True)
    class_year = models.CharField(max_length=4, choices=CLASS_YEAR_CHOICES, blank=True, default="")
    major = models.CharField(max_length=60, blank=True, default="")
    second_major = models.CharField(max_length=60, blank=True, default="")
    minor = models.CharField(max_length=60, blank=True, default="")
    bio = models.CharField(max_length=160, blank=True, default="")
    interests = models.JSONField(default=list, blank=True)
    reply_minutes = models.PositiveIntegerField(null=True, blank=True)

    privacy_bio_interests = models.CharField(max_length=12, choices=VISIBILITY_CHOICES, default="everyone")
    privacy_major_minor = models.CharField(max_length=12, choices=VISIBILITY_CHOICES, default="everyone")
    privacy_clubs = models.CharField(max_length=12, choices=[("connections", "Connections only"), ("private", "Only me")], default="connections")

    # Notification delivery per type (spec §8): In-app, Email or Both. System notices are always in-app.
    # The list of types lives in accounts.services.NOTIFICATION_TYPES.
    notify_connection_requests = models.CharField(max_length=6, choices=CHANNEL_CHOICES, default=BOTH)
    notify_messages = models.CharField(max_length=6, choices=CHANNEL_CHOICES, default=IN_APP)
    notify_clubs = models.CharField(max_length=6, choices=CHANNEL_CHOICES, default=IN_APP)
    notify_events = models.CharField(max_length=6, choices=CHANNEL_CHOICES, default=IN_APP)

    blocked = models.ManyToManyField("self", symmetrical=False, related_name="blocked_by", blank=True)
    onboarding_complete = models.BooleanField(default=False)
    is_demo = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=now)

    objects = TurmaUserManager()

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name or self.email

    # ---- display helpers ----
    @property
    def verified(self) -> bool:
        return True

    @property
    def first(self) -> str:
        return self.name.split(" ")[0]

    @property
    def year_short(self) -> str:
        return class_year_short(self.class_year)

    @property
    def name_year(self) -> str:
        """'Amara K. ’29'"""
        return name_with_year(self.name, self.class_year)

    @property
    def photo_url(self) -> str:
        if self.photo:
            return self.photo.url
        if self.use_google_photo and self.google_photo_url:
            return self.google_photo_url
        return ""

    @property
    def needs_onboarding(self) -> bool:
        return not (self.class_year and self.major)

    @property
    def onboarding_path(self) -> str | None:
        if self.needs_onboarding:
            return "/onboarding/year-major"
        if not self.onboarding_complete:
            return "/onboarding/people" if self.interests else "/onboarding/interests"
        return None



class Connection(models.Model):
    """Students connect (request → accept). Messaging is connections-only (spec §8.3–8.4)."""

    PENDING, ACCEPTED = "pending", "accepted"
    from_user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sent_connections")
    to_user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="received_connections")
    status = models.CharField(max_length=10, choices=[(PENDING, "Pending"), (ACCEPTED, "Accepted")], default=PENDING)
    note = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(default=now)
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Least("from_user_id", "to_user_id"), Greatest("from_user_id", "to_user_id"),
                name="unique_connection_pair",
            ),
            models.CheckConstraint(
                condition=~models.Q(from_user=models.F("to_user")), name="connection_not_self",
            ),
        ]
        ordering = ["-created_at"]

    def other(self, me: User) -> User:
        return self.to_user if self.from_user_id == me.pk else self.from_user


class ConnectionRequestLog(models.Model):
    """Request history for rate limiting and tracking marketplace outreach."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    listing = models.ForeignKey(
        "market.Listing", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    created_at = models.DateTimeField(default=now)


class Notification(models.Model):
    KIND_CHOICES = [
        ("connection_request", "Connections"),
        ("connection_accepted", "Connections"),
        ("message", "Message"),
        ("club_announcement", "Clubs"),
        ("club_request", "Clubs"),
        ("club_approved", "Clubs"),
        ("event_promoted", "Events"),
        ("event_rsvp", "Events"),
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=24, choices=KIND_CHOICES)
    text = models.CharField(max_length=300)
    meta = models.CharField(max_length=60)  # kind label shown before the time: "Connections"
    href = models.CharField(max_length=200)
    actor = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    thread = models.ForeignKey("messaging.Thread", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    seen = models.BooleanField(default=False)
    read = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["-created_at"]


class EmailLog(models.Model):
    """One notification email and its delivery state (spec §8).

    Every email is saved here before it is sent, so a failed send is retried by the scheduled
    `send_notification_emails` command instead of being lost. Failures are logged and visible in
    the Django admin. Bodies never contain message text or connections-only profile details."""

    PENDING, SENDING, SENT, FAILED = "pending", "sending", "sent", "failed"
    STATUS_CHOICES = [(PENDING, "Pending"), (SENDING, "Sending"), (SENT, "Sent"), (FAILED, "Failed")]

    to = models.EmailField()
    subject = models.CharField(max_length=300)
    body = models.TextField(blank=True, default="")
    status = models.CharField(max_length=8, choices=STATUS_CHOICES, default=PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=300, blank=True, default="")
    claimed_at = models.DateTimeField(null=True, blank=True)  # when a sender took it (stale = retry)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "created_at"], name="emaillog_status_idx")]

    def __str__(self) -> str:
        return f"{self.subject} → {self.to} ({self.status})"


class Report(models.Model):
    """Reports go to a moderation queue (spec §8.12)."""

    reporter = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reports_made")
    target_type = models.CharField(max_length=20)  # user | post | comment | thread | problem
    target_id = models.CharField(max_length=60, blank=True, default="")
    reason = models.CharField(max_length=60)
    details = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["-created_at"]
