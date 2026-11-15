"""Events, RSVPs and the capacity waitlist.

An event is always created by a student (`created_by`). It may also be posted on behalf of a club
or group (`host_club_id`). Until the clubs feature ships its own model, that column is a plain
string id checked through `events.hosting.directory()`. See docs/events-backend-handoff.txt for
how to turn it into a real foreign key.
"""

from django.conf import settings
from django.db import models

from core.clock import now
from core.ids import event_id

PUBLIC, CONNECTIONS, MEMBERS = "public", "connections", "members"
VISIBILITY_CHOICES = [
    (PUBLIC, "Everyone at BC"),
    (CONNECTIONS, "My connections"),
    (MEMBERS, "Club / group members"),
]
MAX_EVENT_TAGS = 3


class Event(models.Model):
    id = models.CharField(primary_key=True, max_length=40, default=event_id)
    title = models.CharField(max_length=80)
    description = models.TextField(max_length=1000, blank=True, default="")
    start = models.DateTimeField()
    end = models.DateTimeField()
    location = models.CharField(max_length=120)
    # The event's category: 1–3 labels from core.interests.INTERESTS (the profile vocabulary).
    interest_tags = models.JSONField(default=list, blank=True)
    price = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    price_note = models.CharField(max_length=60, blank=True, default="")
    capacity = models.PositiveIntegerField(null=True, blank=True)  # None = unlimited
    visibility = models.CharField(max_length=12, choices=VISIBILITY_CHOICES, default=PUBLIC)
    flyer = models.FileField(upload_to="flyers/", blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="created_events")
    # Club/group this event is posted under; None = posted by the student personally.
    host_club_id = models.CharField(max_length=40, null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(default=now)
    updated_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["start"]
        indexes = [models.Index(fields=["start"], name="event_start_idx")]
        constraints = [models.CheckConstraint(condition=models.Q(end__gt=models.F("start")), name="event_end_after_start")]

    def __str__(self) -> str:
        return self.title

    @property
    def going(self) -> int:
        """Going count: the `going_count` annotation from services when present, else a query."""
        annotated = getattr(self, "going_count", None)
        return annotated if annotated is not None else self.rsvps.count()

    @property
    def is_free(self) -> bool:
        return not self.price

    @property
    def is_past(self) -> bool:
        return self.end <= now()

    @property
    def spots_left(self) -> int | None:
        if self.capacity is None:
            return None
        return max(0, self.capacity - self.going)

    @property
    def is_full(self) -> bool:
        return self.capacity is not None and self.going >= self.capacity

    @property
    def flyer_url(self) -> str:
        return self.flyer.url if self.flyer else ""


class RSVP(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="rsvps")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="rsvps")
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["created_at"]
        constraints = [models.UniqueConstraint(fields=["event", "user"], name="unique_event_rsvp")]


class WaitlistEntry(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="waitlist")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="event_waitlist")
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [models.UniqueConstraint(fields=["event", "user"], name="unique_event_waitlist")]
