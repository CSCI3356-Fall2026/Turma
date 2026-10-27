"""Clubs: follow/leave, private join requests, alerts, creation, announcements (spec §8.6–8.7)."""

from dataclasses import dataclass, field
from datetime import timedelta

from django.db import transaction
from django.db.models import Q, QuerySet

from accounts.models import User
from accounts.services import ServiceError, blocked_ids, connected_ids, notify
from core.clock import now
from core.constants import CATEGORY_INTERESTS
from core.interests import theme_overlap
from core.fmt import et, major_short, week_bounds

from .models import Club, ClubAlert, ClubFile, JoinRequest, Membership

# Majors that imply interests, for "CS major match" style reasons.
MAJOR_INTERESTS = {
    "Accounting": ["Finance"],
    "Applied Physics": ["Engineering", "Research"],
    "Art History": ["Art", "History"],
    "Biochemistry": ["Medicine", "Research"],
    "Biology": ["Medicine"],
    "Business Analytics": ["AI", "Finance"],
    "Chemistry": ["Research"],
    "Communication": ["Marketing"],
    "Computer Science": ["Coding", "AI"],
    "Economics": ["Finance"],
    "Elementary Education": ["Education"],
    "English": ["Literature", "Writing"],
    "Entrepreneurship": ["Entrepreneurship"],
    "Environmental Geoscience": ["Environment", "Research"],
    "Environmental Studies": ["Environment"],
    "Film Studies": ["Photography"],
    "Finance": ["Finance"],
    "General Management": ["Entrepreneurship", "Leadership"],
    "Geological Sciences": ["Environment", "Research"],
    "Global Public Health and the Common Good": ["Medicine", "Volunteering"],
    "History": ["History"],
    "Human-Centered Engineering": ["Engineering"],
    "International Studies": ["Government", "Travel"],
    "Management and Leadership": ["Leadership", "Entrepreneurship"],
    "Marketing": ["Marketing"],
    "Mathematics": ["AI"],
    "Mathematics/Computer Science": ["Coding", "AI"],
    "Music": ["Music"],
    "Neuroscience": ["Research", "Medicine"],
    "Nursing": ["Medicine"],
    "Philosophy": ["Philosophy"],
    "Physics": ["Research"],
    "Political Science": ["Politics", "Government"],
    "Secondary Education": ["Education"],
    "Sociology": ["Social Justice"],
    "Studio Art": ["Art", "Photography"],
    "Theatre": ["Theater"],
    "Theology": ["Faith & Spirituality"],
    "Transformative Educational Studies": ["Education", "Social Justice"],
}


# ---------------------------------------------------------------- visibility & state

def visible_clubs(me: User) -> QuerySet[Club]:
    """Approved clubs, plus pending clubs I created."""
    return Club.objects.filter(Q(status="approved") | Q(status="pending", created_by=me))


def can_view(me: User, club: Club) -> bool:
    return club.status == "approved" or club.created_by_id == me.pk


def membership(me: User, club: Club) -> Membership | None:
    return club.memberships.filter(user=me).first()


def is_member(me: User, club: Club) -> bool:
    return club.memberships.filter(user=me).exists()


def is_officer(me: User, club: Club) -> bool:
    return club.memberships.filter(user=me, role="officer").exists()


def my_clubs(me: User) -> QuerySet[Club]:
    return Club.objects.filter(memberships__user=me).order_by("name")


def officer_clubs(me: User) -> QuerySet[Club]:
    return Club.objects.filter(memberships__user=me, memberships__role="officer").order_by("name")


def officers(club: Club) -> list[Membership]:
    return list(club.memberships.filter(role="officer").select_related("user").order_by("joined_at"))


def friends_in(me: User, club: Club) -> list[User]:
    ids = connected_ids(me) - blocked_ids(me)
    return list(User.objects.filter(pk__in=ids, memberships__club=club))


def members_preview(me: User, club: Club, n: int = 4) -> list[User]:
    """Member avatars, friends first."""
    hidden = blocked_ids(me)
    friends = [u for u in friends_in(me, club)]
    rest = [m.user for m in club.memberships.select_related("user").exclude(user__pk__in=hidden | {u.pk for u in friends})]
    return (friends + rest)[:n]


def all_members(me: User, club: Club) -> list[Membership]:
    hidden = blocked_ids(me)
    return list(club.memberships.select_related("user").exclude(user__pk__in=hidden).order_by("-role", "user__name"))


def has_alerts(me: User, club: Club) -> bool:
    return ClubAlert.objects.filter(user=me, club=club).exists()


def has_requested(me: User, club: Club) -> bool:
    return JoinRequest.objects.filter(user=me, club=club).exists()


@dataclass
class ClubState:
    club: Club
    member_count: int
    is_member: bool
    is_officer: bool
    title: str
    requested: bool
    alerts: bool
    friends: list[User] = field(default_factory=list)

    @property
    def friend_count(self) -> int:
        return len(self.friends)


def state(me: User, club: Club) -> ClubState:
    m = membership(me, club)
    return ClubState(
        club=club,
        member_count=club.member_count,
        is_member=m is not None,
        is_officer=bool(m and m.is_officer),
        title=m.title if m else "",
        requested=has_requested(me, club),
        alerts=has_alerts(me, club),
        friends=friends_in(me, club),
    )


def next_event(club: Club, me: User | None = None):
    from events.services import upcoming_for_club

    rows = upcoming_for_club(club, me)
    return rows[0] if rows else None


# ---------------------------------------------------------------- actions

def follow(me: User, club: Club) -> str:
    """Follow = join. Private clubs/groups send a join request instead. Returns 'joined' or 'requested'."""
    if not can_view(me, club):
        raise ServiceError("This club isn’t available.")
    if is_member(me, club):
        return "joined"
    if club.is_private:
        JoinRequest.objects.get_or_create(user=me, club=club)
        for m in officers(club):
            notify(m.user, "club_update", f"{me.name} asked to join {club.name}", href=f"/clubs/{club.pk}/manage", actor=me, club=club)
        return "requested"
    with transaction.atomic():
        Membership.objects.create(user=me, club=club, role="member")
        ClubAlert.objects.get_or_create(user=me, club=club)
    return "joined"


def leave(me: User, club: Club) -> None:
    """Leave / Unfollow (same action). Also withdraws a pending join request."""
    with transaction.atomic():
        club.memberships.filter(user=me).delete()
        JoinRequest.objects.filter(user=me, club=club).delete()
        ClubAlert.objects.filter(user=me, club=club).delete()


def toggle_alerts(me: User, club: Club) -> bool:
    """Returns the new state (True = alerts on)."""
    row = ClubAlert.objects.filter(user=me, club=club).first()
    if row:
        row.delete()
        return False
    ClubAlert.objects.create(user=me, club=club)
    return True


def approve_join_request(officer: User, req: JoinRequest) -> None:
    if not is_officer(officer, req.club):
        raise ServiceError("Only officers can approve requests.")
    with transaction.atomic():
        Membership.objects.get_or_create(user=req.user, club=req.club, defaults={"role": "member"})
        notify(req.user, "club_update", f"You’re in {req.club.name}", href=f"/clubs/{req.club.pk}", club=req.club)
        req.delete()


def create_club(
    me: User, *, name: str, type: str, category: str, bio: str, privacy: str, group_chat: bool,
) -> Club:
    """Any student can create a club or group. It starts 'pending', visible only to its creator."""
    name = name.strip()
    errors = validate_club(name=name, category=category, bio=bio)
    if errors:
        raise ServiceError(next(iter(errors.values())))
    words = [w for w in name.split() if w[:1].isalnum()]
    initials = "".join(w[0] for w in words[:2]).upper() or name[:2].upper()
    with transaction.atomic():
        club = Club.objects.create(
            name=name, initials=initials, color="c2", gradient="g1", icon="users",
            type="group" if type == "group" else "club",
            privacy="private" if privacy == "private" else "public",
            category=category, place="", location="", bio=bio.strip(),
            interests=CATEGORY_INTERESTS.get(category, []), verified=False, status="pending",
            has_group_chat=group_chat, created_by=me, member_count_base=0,
        )
        Membership.objects.create(user=me, club=club, role="officer", title="President")
        ClubAlert.objects.create(user=me, club=club)
        if group_chat:
            from messaging.services import ensure_group_thread

            ensure_group_thread(club)
    return club


def validate_club(*, name: str, category: str, bio: str) -> dict[str, str]:
    errors: dict[str, str] = {}
    if not 3 <= len(name.strip()) <= 60:
        errors["name"] = "Use 3 to 60 characters."
    elif Club.objects.filter(name__iexact=name.strip()).exists():
        errors["name"] = "A club with that name already exists."
    if category not in CATEGORY_INTERESTS:
        errors["category"] = "Pick a category."
    if len(bio.strip()) < 20:
        errors["bio"] = "Add a description of at least 20 characters."
    return errors


def approve_club(club: Club) -> None:
    """Dev-only (/dev/approve/<id>): approval is an open decision with Student Programs."""
    club.status = "approved"
    club.save(update_fields=["status"])


# ---------------------------------------------------------------- announcements

def announcement_available(club: Club) -> bool:
    """Officers can announce at most once per calendar week (Mon–Sun)."""
    if not club.last_announcement_at:
        return True
    start, _ = week_bounds(et(now()).date())
    return et(club.last_announcement_at).date() < start


def announce(me: User, club: Club, text: str) -> int:
    """Creates a pinned club post and notifies members (respecting their Clubs pref). Returns member count."""
    from feed.models import Post

    text = text.strip()
    if not is_officer(me, club):
        raise ServiceError("Only officers can send announcements.")
    if not text:
        raise ServiceError("Write an update first.")
    if not announcement_available(club):
        raise ServiceError("You’ve already announced this week. Next announcement available Monday.")
    with transaction.atomic():
        post = Post.objects.create(
            author_club=club, club=club, body=text, pinned=True, announcement=True, officer_post=True,
            interest_tags=club.interests[:1],
        )
        post.club_tags.add(club)
        club.last_announcement_at = now()
        club.save(update_fields=["last_announcement_at"])
        members = list(club.memberships.select_related("user"))
        for m in members:
            notify(m.user, "club_update", f"{club.short_name}: {text[:80]}", href=f"/clubs/{club.pk}", club=club, actor=None)
    return club.member_count


# ---------------------------------------------------------------- files

def add_file(me: User, club: Club, upload) -> ClubFile:
    if not is_officer(me, club):
        raise ServiceError("Only officers can upload files.")
    if upload.size > 10 * 1024 * 1024:
        raise ServiceError("Files can be up to 10 MB.")
    size = upload.size
    label = f"{size / 1024 / 1024:.1f} MB" if size >= 1024 * 1024 else f"{max(1, round(size / 1024))} KB"
    return ClubFile.objects.create(club=club, name=upload.name, size_label=label, file=upload, uploaded_by=me)


# ---------------------------------------------------------------- suggestions

@dataclass
class ClubSuggestion:
    club: Club
    score: int
    reason: str


def _interest_profile(me: User) -> tuple[set[str], set[str]]:
    return set(me.interests), set(MAJOR_INTERESTS.get(me.major or "", []))


def match(me: User, club: Club) -> ClubSuggestion:
    interests, from_major = _interest_profile(me)
    club_interests = set(club.interests or CATEGORY_INTERESTS.get(club.category, []))
    by_interest = interests & club_interests
    by_major = from_major & club_interests
    score = len(by_interest) * 3 + len(by_major) * 2 + theme_overlap(interests, club_interests)  # related theme: a small boost
    if by_interest:
        reason = club.meets_short or club.meets or club.category
    elif by_major:
        reason = f"{major_short(me.major)} major match"
    else:
        reason = club.meets_short or club.category
    return ClubSuggestion(club, score, reason)


def suggest_clubs(me: User, *, include_member: bool = False, limit: int | None = None, only_matches: bool = False) -> list[ClubSuggestion]:
    """Approved public clubs ranked by interest/major match."""
    rows = Club.objects.filter(status="approved", privacy="public")
    if not include_member:
        rows = rows.exclude(memberships__user=me)
    out = [match(me, c) for c in rows]
    if only_matches:
        out = [s for s in out if s.score > 0]
    out.sort(key=lambda s: (-s.score, -s.club.member_count, s.club.name))
    return out[:limit] if limit else out


def similar_clubs(me: User, club: Club, limit: int = 2) -> list[Club]:
    pool = Club.objects.filter(status="approved", privacy="public").exclude(pk=club.pk).exclude(memberships__user=me)
    same = [c for c in pool if c.category == club.category or set(c.interests) & set(club.interests)]
    rest = [c for c in pool if c not in same]
    return (same + sorted(rest, key=lambda c: -c.member_count))[:limit]


def interest_caption(me: User) -> str:
    """'Running + music' — your top 2 interests, second lowercased and shortened."""
    top = me.interests[:2]
    if not top:
        return "Popular at BC"
    if len(top) == 1:
        return top[0]
    second = top[1].removeprefix("Live ").lower()
    return f"{top[0]} + {second}"


def weekly_reset_label() -> str:
    return "Next announcement available Monday"


def since(days: int):
    return now() - timedelta(days=days)


# ---------------------------------------------------------------- page helpers (directory, club page, dashboard)

def directory_clubs(category: str = "") -> QuerySet[Club]:
    """Browse: approved public clubs A→Z, optionally one category."""
    rows = Club.objects.filter(status="approved", privacy="public")
    if category:
        rows = rows.filter(category=category)
    return rows.order_by("name")


def for_you(me: User) -> list[Club]:
    """Directory 'Clubs for you': approved public clubs ranked by interest/major match. Clubs you already
    belong to stay in the list (they render in the member state); with no matches, the popular ones."""
    rows = suggest_clubs(me, include_member=True, only_matches=True) or suggest_clubs(me, include_member=True, limit=6)
    return [s.club for s in rows]


def pending_clubs(me: User) -> QuerySet[Club]:
    """Clubs I created that are still waiting for review (visible only to me)."""
    return Club.objects.filter(status="pending", created_by=me).order_by("name")


def club_posts(me: User, club: Club) -> list:
    """Posts shown on a club page: pinned first, then newest (feed.services.PostCard)."""
    from feed.models import Post
    from feed.services import card

    rows = (
        Post.objects.select_related("author_user", "author_club", "club", "event")
        .filter(club=club)
        .exclude(author_user__in=blocked_ids(me))
        .order_by("-pinned", "-created_at")
    )
    return [card(me, p) for p in rows]


def rsvp_progress(going: int, invited: int) -> int:
    """Filled segments of the 5-segment dashboard progress bar: round(going / invited × 5), half up."""
    if invited <= 0:
        return 0
    return max(0, min(5, int(going / invited * 5 + 0.5)))
