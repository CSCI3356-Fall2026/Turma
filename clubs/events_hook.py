"""Tells the events feature about clubs (docs/events-backend-handoff.txt, section 7).

Registered in turma/settings.py as EVENTS_CLUB_DIRECTORY. Events never import clubs directly; they
ask this object:
  * who may post an event as a club: its officers and its president (Membership.is_officer),
  * which clubs a student belongs to: for "Club members" events,
  * a club's name: for the host line on event cards.
"""

from events.hosting import HostOption

from .models import Club, Membership

OFFICER_ROLES = (Membership.OFFICER, Membership.PRESIDENT)


class ClubEventDirectory:
    def postable_hosts(self, user) -> list[HostOption]:
        """Clubs `user` may post events for, by name."""
        if not getattr(user, "pk", None):
            return []
        clubs = Club.objects.filter(memberships__user=user, memberships__role__in=OFFICER_ROLES).order_by("name")
        return [HostOption(c.pk, c.name, "club") for c in clubs]

    def can_post_for(self, user, club_id: str) -> bool:
        if not club_id or not getattr(user, "pk", None):
            return False
        return Membership.objects.filter(club_id=club_id, user=user, role__in=OFFICER_ROLES).exists()

    def club_name(self, club_id: str) -> str:
        return Club.objects.filter(pk=club_id).values_list("name", flat=True).first() or ""

    def member_club_ids(self, user) -> set[str]:
        if not getattr(user, "pk", None):
            return set()
        return set(Membership.objects.filter(user=user).values_list("club_id", flat=True))
