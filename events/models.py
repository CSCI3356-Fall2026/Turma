from django.conf import settings
from django.db import models

from core.clock import now
from core.ids import event_id

TYPE_CHOICES = [(t, t) for t in ["Social", "Music", "Sports", "Academic", "Service", "Study", "Meeting"]]
AREA_CHOICES = [(a, a) for a in ["Upper", "Lower", "Middle", "Newton", "Off-campus"]]


class Event(models.Model):
    id = models.CharField(primary_key=True, max_length=40, default=event_id)
    title = models.CharField(max_length=80)
    host_club = models.ForeignKey("clubs.Club", on_delete=models.CASCADE, null=True, blank=True, related_name="events")
    host_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="hosted_events")
    type = models.CharField(max_length=10, choices=TYPE_CHOICES, default="Social")
    start = models.DateTimeField()
    end = models.DateTimeField()
    place = models.CharField(max_length=80)
    area = models.CharField(max_length=12, choices=AREA_CHOICES, default="Middle")
    price = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    price_note = models.CharField(max_length=60, blank=True, default="")
    capacity = models.PositiveIntegerField(null=True, blank=True)
    invited_count = models.PositiveIntegerField(null=True, blank=True)
    description = models.TextField(max_length=500)
    gradient = models.CharField(max_length=3, default="g1")
    icon = models.CharField(max_length=20, default="spark")
    flyer = models.FileField(upload_to="flyers/", blank=True)
    visibility = models.CharField(max_length=7, choices=[("public", "Public"), ("invite", "Invite-only")], default="public")
    invited_users = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="event_invites")
    invited_clubs = models.ManyToManyField("clubs.Club", blank=True, related_name="event_invites")
    going_count_base = models.PositiveIntegerField(default=0)  # displayed going = base + RSVPs
    interested = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="interested_events")
    interested_count_base = models.PositiveIntegerField(default=0)
    reminded = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="+")
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["start"]

    def __str__(self) -> str:
        return self.title

    @property
    def host_name(self) -> str:
        return self.host_club.name if self.host_club_id else (self.host_user.name if self.host_user else "")

    @property
    def photo_url(self) -> str:
        """Uploaded flyer, else the demo photo, else "" (the page shows the gradient art)."""
        from core.seed_images import seed_image

        return self.flyer.url if self.flyer else seed_image("events", self.pk)

    @property
    def going_count(self) -> int:
        return self.going_count_base + self.rsvps.count()

    @property
    def interested_count(self) -> int:
        return self.interested_count_base + self.interested.count()

    @property
    def spots_left(self) -> int | None:
        if self.capacity is None:
            return None
        return max(0, self.capacity - self.going_count)

    @property
    def is_full(self) -> bool:
        return self.capacity is not None and self.going_count >= self.capacity

    @property
    def is_free(self) -> bool:
        return not self.price

    @property
    def filter_type(self) -> str:
        """Study and Meeting count as Academic in filters."""
        return "Academic" if self.type in ("Study", "Meeting") else self.type


class RSVP(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="rsvps")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="rsvps")
    created_at = models.DateTimeField(default=now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event", "user"], name="unique_rsvp")]
        ordering = ["created_at"]


class WaitlistEntry(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="waitlist")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(default=now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event", "user"], name="unique_waitlist")]
        ordering = ["created_at"]


class EventComment(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="comments")
    author_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    author_club = models.ForeignKey("clubs.Club", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    text = models.CharField(max_length=500)
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["created_at"]

    @property
    def author_name(self) -> str:
        return self.author_club.name if self.author_club_id else self.author_user.name


class EventAlert(models.Model):
    """'Alert me to new matches' on desktop All events: a saved filter set."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    filters = models.JSONField(default=dict)
    created_at = models.DateTimeField(default=now)
