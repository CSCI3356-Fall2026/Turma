"""Club rules. Views call these and never check roles themselves.

Who can do what:
    any student   browse, create a club, join (or ask to join) one
    member        see the member list, leave
    officer       + edit details, post announcements, approve requests, remove members
    president     + promote/demote officers, hand over the presidency, delete the club

Every club always has exactly one president. They can't simply leave: they hand the club to
someone else first, or delete it. If a president deletes their account, the club passes to the
longest-serving officer, else the longest-serving member, else it is removed.
"""

from django.db import IntegrityError, transaction
from django.db.models import Count, Q, QuerySet

from accounts.models import COLOR_CHOICES, User
from accounts.services import ServiceError, blocked_ids, notify

from .models import CATEGORY_CHOICES, Announcement, Club, JoinRequest, Membership

CATEGORIES = [c for c, _ in CATEGORY_CHOICES]
NAME_MAX, DESCRIPTION_MAX, MEETS_MAX, ANNOUNCEMENT_MAX, TITLE_MAX = 60, 600, 80, 1000, 40


# ---------------------------------------------------------------- reading

def membership(me: User, club: Club) -> Membership | None:
    return club.memberships.filter(user=me).first()


def role_of(me: User, club: Club) -> str | None:
    m = membership(me, club)
    return m.role if m else None


def is_member(me: User, club: Club) -> bool:
    return club.memberships.filter(user=me).exists()


def is_officer(me: User, club: Club) -> bool:
    """Officer or president. Events use this to decide who can post for a club."""
    return club.memberships.filter(user=me, role__in=[Membership.OFFICER, Membership.PRESIDENT]).exists()


def is_president(me: User, club: Club) -> bool:
    return club.memberships.filter(user=me, role=Membership.PRESIDENT).exists()


def has_requested(me: User, club: Club) -> bool:
    return club.join_requests.filter(user=me).exists()


def directory(q: str = "", category: str = "") -> QuerySet[Club]:
    """All clubs, with member counts, filtered by a name/description search and a category."""
    clubs = Club.objects.annotate(member_count=Count("memberships"))
    if q:
        clubs = clubs.filter(Q(name__icontains=q) | Q(description__icontains=q))
    if category in CATEGORIES:
        clubs = clubs.filter(category=category)
    return clubs.order_by("name")


def my_clubs(me: User) -> QuerySet[Club]:
    return directory().filter(memberships__user=me)


def members(me: User, club: Club) -> list[Membership]:
    """Officers first (president on top), then members by join date. People with a block
    either way are left out, the same as everywhere else in Turma."""
    rank = {Membership.PRESIDENT: 0, Membership.OFFICER: 1, Membership.MEMBER: 2}
    hidden = blocked_ids(me)
    rows = [m for m in club.memberships.select_related("user") if m.user_id not in hidden]
    return sorted(rows, key=lambda m: (rank[m.role], m.joined_at, m.pk))


def officers(club: Club) -> QuerySet[Membership]:
    return club.memberships.filter(role__in=[Membership.OFFICER, Membership.PRESIDENT]).select_related("user")


def pending_requests(club: Club) -> QuerySet[JoinRequest]:
    return club.join_requests.select_related("user")


# ---------------------------------------------------------------- guards

def _require_member(me: User, club: Club) -> Membership:
    m = membership(me, club)
    if m is None:
        raise ServiceError("You’re not a member of this club.")
    return m


def _require_officer(me: User, club: Club) -> Membership:
    m = membership(me, club)
    if m is None or not m.is_officer:
        raise ServiceError("Only club officers can do that.")
    return m


def _require_president(me: User, club: Club) -> Membership:
    m = membership(me, club)
    if m is None or m.role != Membership.PRESIDENT:
        raise ServiceError("Only the club president can do that.")
    return m


def _target(club: Club, user: User) -> Membership:
    m = club.memberships.filter(user=user).first()
    if m is None:
        raise ServiceError("That student isn’t in this club anymore.")
    return m


# ---------------------------------------------------------------- creating and editing

def _clean(fields: dict[str, str], club: Club | None = None) -> dict[str, str]:
    """Trimmed, validated club fields. Raises ServiceError with the first problem found."""
    name = " ".join(fields.get("name", "").split())
    description = fields.get("description", "").strip()
    meets = " ".join(fields.get("meets", "").split())
    category = fields.get("category", "")
    privacy = fields.get("privacy", Club.OPEN)
    if not name:
        raise ServiceError("Give the club a name.")
    if len(name) > NAME_MAX:
        raise ServiceError(f"Club names can be up to {NAME_MAX} characters.")
    taken = Club.objects.filter(name__iexact=name)
    if club is not None:
        taken = taken.exclude(pk=club.pk)
    if taken.exists():
        raise ServiceError("A club with that name already exists.")
    if category not in CATEGORIES:
        raise ServiceError("Pick a category.")
    if not description:
        raise ServiceError("Add a short description so students know what the club does.")
    if len(description) > DESCRIPTION_MAX:
        raise ServiceError(f"Descriptions can be up to {DESCRIPTION_MAX} characters.")
    if len(meets) > MEETS_MAX:
        raise ServiceError(f"Keep the meeting time under {MEETS_MAX} characters.")
    if privacy not in (Club.OPEN, Club.REQUEST):
        privacy = Club.OPEN
    return {"name": name, "description": description, "meets": meets, "category": category, "privacy": privacy}


def initials_for(name: str) -> str:
    """'Heights Film Society' → 'HFS', 'Chess' → 'CH'. Small words are skipped."""
    words = [w for w in name.split() if w.lower() not in {"of", "the", "and", "for", "at", "bc", "&"}] or name.split()
    if len(words) == 1:
        return words[0][:2].upper()
    return "".join(w[0] for w in words[:3]).upper()


def color_for(name: str) -> str:
    """A steady avatar color per club name, so the directory isn't one wall of maroon."""
    return COLOR_CHOICES[sum(map(ord, name.lower())) % len(COLOR_CHOICES)][0]


def create_club(me: User, **fields: str) -> Club:
    """Anyone can start a club. It's listed right away and the creator becomes its president."""
    data = _clean(fields)
    try:
        with transaction.atomic():
            club = Club.objects.create(
                **data, initials=initials_for(data["name"]), color=color_for(data["name"]), created_by=me,
            )
            Membership.objects.create(club=club, user=me, role=Membership.PRESIDENT)
    except IntegrityError:  # someone took the name a moment earlier
        raise ServiceError("A club with that name already exists.")
    return club


def update_club(me: User, club: Club, **fields: str) -> Club:
    _require_officer(me, club)
    data = _clean(fields, club)
    was_request = club.needs_approval
    for k, v in data.items():
        setattr(club, k, v)
    club.initials = initials_for(club.name)
    with transaction.atomic():
        club.save()
        if was_request and not club.needs_approval:
            # Opening the club lets everyone who was waiting in.
            for r in club.join_requests.all():
                Membership.objects.get_or_create(club=club, user=r.user)
            club.join_requests.all().delete()
    return club


def delete_club(me: User, club: Club) -> None:
    _require_president(me, club)
    club.delete()


# ---------------------------------------------------------------- joining and leaving

def join(me: User, club: Club) -> str:
    """Join an open club, or ask to join one that needs approval. Returns "joined" or "requested"."""
    if is_member(me, club):
        raise ServiceError("You’re already in this club.")
    if club.needs_approval:
        _, created = JoinRequest.objects.get_or_create(club=club, user=me)
        if not created:
            raise ServiceError("Your request is already waiting for an officer.")
        for m in officers(club):
            notify(m.user, "club_request", f"{me.name} asked to join {club.name}",
                   href=f"/clubs/{club.pk}/manage", actor=me)
        return "requested"
    Membership.objects.get_or_create(club=club, user=me)
    return "joined"


def cancel_request(me: User, club: Club) -> None:
    if not club.join_requests.filter(user=me).delete()[0]:
        raise ServiceError("There’s no request to cancel.")


def leave(me: User, club: Club) -> None:
    m = _require_member(me, club)
    if m.role == Membership.PRESIDENT:
        raise ServiceError("Make someone else president before you leave, or delete the club.")
    _remove_membership(m)


def _remove_membership(member: Membership) -> None:
    from events.models import PUBLIC, Event
    from events.services import release_inaccessible_rsvps

    events = Event.objects.filter(host_club_id=member.club_id).exclude(visibility=PUBLIC)
    user = member.user
    with transaction.atomic():
        member.delete()
        release_inaccessible_rsvps(events, user)


# ---------------------------------------------------------------- officer tools

def approve_request(me: User, club: Club, request_id: int) -> User:
    _require_officer(me, club)
    r = club.join_requests.select_related("user").filter(pk=request_id).first()
    if r is None:
        raise ServiceError("That request isn’t there anymore.")
    with transaction.atomic():
        Membership.objects.get_or_create(club=club, user=r.user)
        r.delete()
    notify(r.user, "club_approved", f"You’re in. {club.name} accepted your request",
           href=f"/clubs/{club.pk}", actor=me)
    return r.user


def decline_request(me: User, club: Club, request_id: int) -> User:
    _require_officer(me, club)
    r = club.join_requests.select_related("user").filter(pk=request_id).first()
    if r is None:
        raise ServiceError("That request isn’t there anymore.")
    r.delete()
    return r.user


def remove_member(me: User, club: Club, user: User) -> None:
    """Officers can remove members. Only the president can remove an officer. Nobody removes
    the president, and you leave instead of removing yourself."""
    mine = _require_officer(me, club)
    if user.pk == me.pk:
        raise ServiceError("Use Leave club to leave.")
    target = _target(club, user)
    if target.role == Membership.PRESIDENT:
        raise ServiceError("The president can’t be removed.")
    if target.role == Membership.OFFICER and mine.role != Membership.PRESIDENT:
        raise ServiceError("Only the president can remove an officer.")
    _remove_membership(target)


def set_role(me: User, club: Club, user: User, role: str, title: str = "") -> Membership:
    """Make a member an officer (with an optional title like "Treasurer"), or back to member."""
    _require_president(me, club)
    if role not in (Membership.MEMBER, Membership.OFFICER):
        raise ServiceError("Pick member or officer.")
    if user.pk == me.pk:
        raise ServiceError("Hand over the presidency to change your own role.")
    target = _target(club, user)
    title = " ".join(title.split())
    if len(title) > TITLE_MAX:
        raise ServiceError(f"Titles can be up to {TITLE_MAX} characters.")
    target.role = role
    target.title = title if role == Membership.OFFICER else ""
    target.save(update_fields=["role", "title"])
    return target


def transfer_presidency(me: User, club: Club, user: User) -> None:
    """The new president must already be in the club. The old one stays on as an officer."""
    mine = _require_president(me, club)
    if user.pk == me.pk:
        raise ServiceError("You’re already the president.")
    target = _target(club, user)
    with transaction.atomic():
        mine.role, mine.title = Membership.OFFICER, ""
        mine.save(update_fields=["role", "title"])  # first, so there's never a second president
        target.role, target.title = Membership.PRESIDENT, ""
        target.save(update_fields=["role", "title"])


# ---------------------------------------------------------------- announcements

def announce(me: User, club: Club, text: str) -> Announcement:
    _require_officer(me, club)
    text = text.strip()
    if not text:
        raise ServiceError("Write something to announce.")
    if len(text) > ANNOUNCEMENT_MAX:
        raise ServiceError(f"Announcements can be up to {ANNOUNCEMENT_MAX} characters.")
    a = Announcement.objects.create(club=club, author=me, text=text)
    for m in club.memberships.exclude(user=me).select_related("user"):
        notify(m.user, "club_announcement", f"New announcement in {club.name}", href=f"/clubs/{club.pk}", actor=me)
    return a


def delete_announcement(me: User, club: Club, announcement_id: int) -> None:
    _require_officer(me, club)
    if not club.announcements.filter(pk=announcement_id).delete()[0]:
        raise ServiceError("That announcement isn’t there anymore.")


# ---------------------------------------------------------------- account deletion

def hand_off_clubs(user: User) -> None:
    """Before an account is deleted: pass each club it leads to the longest-serving officer,
    else the longest-serving member. A club with nobody else left is removed."""
    for m in Membership.objects.filter(user=user, role=Membership.PRESIDENT).select_related("club"):
        club = m.club
        rest = club.memberships.exclude(user=user)
        heir = rest.filter(role=Membership.OFFICER).first() or rest.first()
        with transaction.atomic():
            m.delete()
            if heir is None:
                club.delete()
            else:
                heir.role, heir.title = Membership.PRESIDENT, ""
                heir.save(update_fields=["role", "title"])
