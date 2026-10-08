from django.conf import settings
from django.db import models

from core.clock import now
from core.ids import club_id

COLOR_CHOICES = [("", "Maroon"), ("c2", "Blue"), ("c3", "Green"), ("c4", "Bronze"), ("c5", "Violet")]


class Club(models.Model):
    """A club or group. New ones start 'pending' and are visible only to their creator (spec §8.6)."""

    id = models.CharField(primary_key=True, max_length=40, default=club_id)
    name = models.CharField(max_length=60, unique=True)
    initials = models.CharField(max_length=3)
    color = models.CharField(max_length=3, choices=COLOR_CHOICES, blank=True, default="")
    gradient = models.CharField(max_length=3, default="g1")
    icon = models.CharField(max_length=20, default="users")
    type = models.CharField(max_length=6, choices=[("club", "Club"), ("group", "Group")], default="club")
    privacy = models.CharField(max_length=8, choices=[("public", "Public"), ("private", "Private")], default="public")
    category = models.CharField(max_length=10)  # Sports | Arts | Service | Academic | Social
    place = models.CharField(max_length=60, blank=True, default="")  # cover line "Sports · Chestnut Hill"
    location = models.CharField(max_length=60, blank=True, default="")
    meets = models.CharField(max_length=60, blank=True, default="")  # "Sat 9am · Reservoir"
    meets_short = models.CharField(max_length=80, blank=True, default="")  # "Saturdays 9am at the Reservoir"
    contact = models.CharField(max_length=60, blank=True, default="")
    dues = models.CharField(max_length=30, default="Free")
    bio = models.TextField()
    interests = models.JSONField(default=list, blank=True)  # for matching suggestions
    verified = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=[("approved", "Approved"), ("pending", "Pending")], default="pending")
    member_count_base = models.IntegerField(default=0)  # displayed members = base + memberships
    upcoming_label = models.CharField(max_length=40, default="Upcoming events")
    event_noun = models.CharField(max_length=20, default="event")
    has_group_chat = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(default=now)
    last_announcement_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    @property
    def member_count(self) -> int:
        return self.member_count_base + self.memberships.count()

    @property
    def is_private(self) -> bool:
        return self.privacy == "private"

    @property
    def privacy_label(self) -> str:
        kind = "club" if self.type == "club" else "group"
        return f"{'Private' if self.is_private else 'Public'} {kind}"

    @property
    def short_name(self) -> str:
        """'Running Club' for 'BC Running Club'."""
        return self.name.removeprefix("BC ")

    @property
    def cover_url(self) -> str:
        """Demo cover photo, else "" (the page shows the gradient cover)."""
        from core.seed_images import seed_image

        return seed_image("clubs", self.pk)


class Membership(models.Model):
    """'Follow' = join (role member); officers manage the club."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=8, choices=[("member", "Member"), ("officer", "Officer")], default="member")
    title = models.CharField(max_length=40, blank=True, default="")  # "President"
    alerts = models.BooleanField(default=True)
    joined_at = models.DateTimeField(default=now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "club"], name="unique_membership")]
        ordering = ["joined_at"]

    @property
    def is_officer(self) -> bool:
        return self.role == "officer"


class JoinRequest(models.Model):
    """Following a private club or group sends a join request to its officers."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="join_requests")
    created_at = models.DateTimeField(default=now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "club"], name="unique_join_request")]


class ClubAlert(models.Model):
    """'Get club alerts' bell, available to members and non-members."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="alert_subs")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "club"], name="unique_club_alert")]


class ClubFile(models.Model):
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="files")
    name = models.CharField(max_length=120)
    size_label = models.CharField(max_length=20)
    file = models.FileField(upload_to="club_files/", blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["-created_at"]
