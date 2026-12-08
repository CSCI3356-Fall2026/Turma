from events.hosting import HostOption

from .models import Club, Membership


class ClubDirectory:
    def postable_hosts(self, user):
        clubs = Club.objects.filter(memberships__user=user, memberships__role__in=[Membership.OFFICER, Membership.PRESIDENT])
        return [HostOption(club.pk, club.name, "club") for club in clubs]

    def can_post_for(self, user, club_id):
        return Membership.objects.filter(user=user, club_id=club_id, role__in=[Membership.OFFICER, Membership.PRESIDENT]).exists()

    def club_name(self, club_id):
        return Club.objects.filter(pk=club_id).values_list("name", flat=True).first() or ""

    def club_names(self, club_ids):
        return dict(Club.objects.filter(pk__in=club_ids).values_list("pk", "name"))

    def member_club_ids(self, user):
        return set(Membership.objects.filter(user=user).values_list("club_id", flat=True))
