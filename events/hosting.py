"""The seam between events and the (upcoming) clubs feature.

Events never import the clubs app. They ask `directory()` instead, which returns whatever object
`settings.EVENTS_CLUB_DIRECTORY` names (a dotted path to a class or instance), or a null directory
while clubs isn't built yet. With the null directory, nobody can post for a club and club-only
events are visible to their creator alone.

Rules the clubs implementation must follow (agreed for Delivery):
  * kind "club":  officers and admins of the club may post / edit / delete its events.
  * kind "group": the student who created the group may post / edit / delete its events.
  * member_club_ids(user) = every club/group the user belongs to (members, officers, admins,
    and the group creator). It controls who can see "members"-only events.
"""

from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

from django.conf import settings
from django.utils.module_loading import import_string


@dataclass(frozen=True)
class HostOption:
    """A club/group a student may post an event under."""

    id: str
    name: str
    kind: str  # "club" | "group"


class ClubDirectory(Protocol):
    def postable_hosts(self, user) -> list[HostOption]:
        """Clubs/groups `user` may post events for (officer/admin of a club, creator of a group)."""

    def can_post_for(self, user, club_id: str) -> bool:
        """True if `user` may create, edit and delete events hosted by `club_id`."""

    def club_name(self, club_id: str) -> str:
        """Display name for a host club id ("" if unknown)."""

    # Optional: club_names(club_ids) -> {id: name} in one query. Event cards use it when present.

    def member_club_ids(self, user) -> set[str]:
        """Ids of every club/group `user` belongs to."""


class NullClubDirectory:
    """Used until the clubs feature registers a real directory."""

    def postable_hosts(self, user) -> list[HostOption]:
        return []

    def can_post_for(self, user, club_id: str) -> bool:
        return False

    def club_name(self, club_id: str) -> str:
        return ""

    def club_names(self, club_ids) -> dict[str, str]:
        return {}

    def member_club_ids(self, user) -> set[str]:
        return set()


@lru_cache(maxsize=4)
def _load(path: str | None) -> ClubDirectory:
    if not path:
        return NullClubDirectory()
    obj = import_string(path)
    return obj() if isinstance(obj, type) else obj


def directory() -> ClubDirectory:
    return _load(getattr(settings, "EVENTS_CLUB_DIRECTORY", None))
