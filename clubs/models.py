"""Clubs: student-run organizations, their members and officers, join requests and announcements.

Roles go member < officer < president. Every club has exactly one president; the rules about who
can do what live in clubs.services, never in templates.
"""

from django.db import models
from django.db.models.signals import post_save, pre_delete
from django.dispatch import receiver

from accounts.models import COLOR_CHOICES, User
from core.clock import now
from core.ids import club_id
from core.interests import INTEREST_THEMES

CATEGORY_CHOICES = [(theme, theme) for theme in INTEREST_THEMES]


class Club(models.Model):
    OPEN, REQUEST = "open", "request"
    PRIVACY_CHOICES = [(OPEN, "Anyone can join"), (REQUEST, "Officers approve new members")]

    id = models.CharField(primary_key=True, max_length=40, default=club_id)
    name = models.CharField(max_length=60, unique=True)
    initials = models.CharField(max_length=3)
    color = models.CharField(max_length=3, choices=COLOR_CHOICES, blank=True, default="")
    photo = models.FileField(upload_to="club_photos/", blank=True)
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES)
    description = models.TextField(max_length=600)
    meets = models.CharField(max_length=80, blank=True, default="")  # "Thursdays 7pm, Devlin 008"
    privacy = models.CharField(max_length=8, choices=PRIVACY_CHOICES, default=OPEN)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    @property
    def needs_approval(self) -> bool:
        return self.privacy == self.REQUEST

    @property
    def photo_url(self) -> str:
        """URL for the club's uploaded photo, or empty string (falls back to initials avatar)."""
        return self.photo.url if self.photo else ""


class Membership(models.Model):
    MEMBER, OFFICER, PRESIDENT = "member", "officer", "president"
    ROLE_CHOICES = [(MEMBER, "Member"), (OFFICER, "Officer"), (PRESIDENT, "President")]

    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="club_memberships")
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default=MEMBER)
    title = models.CharField(max_length=40, blank=True, default="")  # "Treasurer"
    joined_at = models.DateTimeField(default=now)
    chat_read_at = models.DateTimeField(null=True, blank=True)  # last time they opened the club chat (unread in Messages)

    class Meta:
        ordering = ["joined_at", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["club", "user"], name="unique_club_member"),
            models.UniqueConstraint(
                fields=["club"], condition=models.Q(role="president"), name="one_president_per_club",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} in {self.club} ({self.role})"

    @property
    def is_officer(self) -> bool:
        """Officers and the president run the club."""
        return self.role in (self.OFFICER, self.PRESIDENT)


class MembershipSpell(models.Model):
    """One continuous stretch of someone being in a club, for membership analytics. Membership rows
    are deleted when someone leaves, so this is the only record of who was in a club when.

    Kept in step with Membership by the signals below (any create or delete, including the admin,
    cascades and account deletion), never written by hand. When an account is deleted, `user`
    becomes null: the club's past headcounts stay right, but nothing personal is kept.
    """

    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="membership_spells")
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    joined_at = models.DateTimeField(default=now)
    left_at = models.DateTimeField(null=True, blank=True)  # null while still a member

    class Meta:
        ordering = ["joined_at", "pk"]
        indexes = [
            models.Index(fields=["club", "joined_at"], name="spell_club_joined_idx"),
            models.Index(fields=["club", "left_at"], name="spell_club_left_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.user or 'Deleted account'} in {self.club}: {self.joined_at:%Y-%m-%d} to {self.left_at or 'now'}"


class JoinRequest(models.Model):
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="join_requests")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="club_requests")
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [models.UniqueConstraint(fields=["club", "user"], name="unique_club_request")]


class Announcement(models.Model):
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="announcements")
    author = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    text = models.TextField(max_length=1000)
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["-created_at", "-pk"]


class ClubMessage(models.Model):
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="chat_messages")
    sender = models.ForeignKey(User, on_delete=models.CASCADE)
    text = models.TextField(max_length=2000)
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["created_at", "pk"]


@receiver(pre_delete, sender=Club)
def delete_club_events(sender, instance, using, **kwargs):
    from events.models import Event

    Event.objects.using(using).filter(host_club_id=instance.pk).delete()


@receiver(post_save, sender=Membership)
def open_membership_spell(sender, instance, created, raw=False, using=None, **kwargs):
    if created and not raw:
        MembershipSpell.objects.using(using).create(club_id=instance.club_id, user_id=instance.user_id,
                                                    joined_at=instance.joined_at)


@receiver(pre_delete, sender=Membership)
def close_membership_spell(sender, instance, using, **kwargs):
    # pre_delete, not post_delete: on account deletion Django nulls MembershipSpell.user before it
    # deletes memberships, and the open spell could no longer be found.
    (MembershipSpell.objects.using(using)
     .filter(club_id=instance.club_id, user_id=instance.user_id, left_at__isnull=True)
     .update(left_at=now()))
