"""Home feed and posts (spec §11.2–11.3)."""

from dataclasses import dataclass, field
from urllib.parse import urlparse

from django.db import transaction

from accounts.models import User
from accounts.services import ServiceError, blocked_ids, connected_ids
from clubs.models import Club
from clubs.services import is_officer
from core.constants import EVENT_TYPE_ART, PLACE_AREAS
from core.fmt import et, today

from .models import Post, PostComment


@dataclass
class HomeFilters:
    when: str = ""  # "" | "tonight" | "weekend"
    free: bool = False
    near_me: bool = False
    interests: list[str] = field(default_factory=list)

    @property
    def active(self) -> bool:
        return bool(self.when or self.free or self.near_me or self.interests)

    def caption(self) -> str:
        """'Tonight · Live music · CS active'"""
        parts = []
        if self.when:
            parts.append({"tonight": "Tonight", "weekend": "This weekend"}[self.when])
        if self.free:
            parts.append("Free")
        if self.near_me:
            parts.append("Near me")
        parts += self.interests
        return f"{' · '.join(parts)} active" if parts else ""

    def as_dict(self) -> dict:
        return {"when": self.when, "free": self.free, "near_me": self.near_me, "interests": self.interests}

    @classmethod
    def from_dict(cls, d: dict | None) -> "HomeFilters":
        d = d or {}
        return cls(
            when=d.get("when", "") if d.get("when") in ("tonight", "weekend") else "",
            free=bool(d.get("free")), near_me=bool(d.get("near_me")),
            interests=[i for i in d.get("interests", []) if isinstance(i, str)],
        )


@dataclass
class PostCard:
    """Everything the .club-post include needs."""

    post: Post
    meta: str = ""
    suggested: bool = False
    show_follow: bool = False
    liked: bool = False
    like_count: int = 0
    comment_count: int = 0

    @property
    def author_href(self) -> str:
        p = self.post
        return f"/clubs/{p.author_club_id}" if p.author_club_id else f"/u/{p.author_user_id}"

    @property
    def follow_club(self) -> Club | None:
        return self.post.author_club if self.post.author_club_id else None


def card(me: User, post: Post, *, meta: str = "", suggested: bool = False, show_follow: bool = False) -> PostCard:
    return PostCard(
        post=post, meta=meta, suggested=suggested, show_follow=show_follow,
        liked=post.liked_by.filter(pk=me.pk).exists(), like_count=post.like_count, comment_count=post.comment_count,
    )


def _base_qs(me: User):
    hidden = blocked_ids(me)
    return (
        Post.objects.select_related("author_user", "author_club", "club", "event")
        .exclude(author_user__in=hidden)
        .filter(feed_hidden=False)
    )


def _club_meta(club: Club, officer: bool) -> str:
    meta = f"Club · {club.member_count} members"
    return f"{meta} · officer post" if officer else meta


def followed_posts(me: User) -> list[PostCard]:
    """Posts from clubs you follow and from your connections."""
    my_clubs = set(me.memberships.values_list("club_id", flat=True))
    friends = connected_ids(me)
    out: list[PostCard] = []
    for p in _base_qs(me):
        if p.author_club_id and p.author_club_id in my_clubs:
            out.append(card(me, p, meta=_club_meta(p.author_club, p.officer_post)))
        elif p.author_user_id and (p.author_user_id in friends or p.author_user_id == me.pk) and not p.club_id:
            out.append(card(me, p, meta="Friend" if p.author_user_id != me.pk else ""))
    return out


def suggested_posts(me: User) -> list[PostCard]:
    """Posts from clubs you don't follow whose interest tags overlap yours (popular ones if no interests)."""
    my_clubs = set(me.memberships.values_list("club_id", flat=True))
    interests = set(me.interests)
    out = []
    for p in _base_qs(me).filter(author_club__isnull=False, author_club__status="approved"):
        if p.author_club_id in my_clubs:
            continue
        if interests and not (set(p.interest_tags) & interests):
            continue
        out.append(card(me, p, meta=f"Suggested · {p.author_club.member_count} members", suggested=True, show_follow=True))
    if not interests:
        out.sort(key=lambda c: -c.like_count)
    return out


def _filter_by_interests(cards: list[PostCard], f: HomeFilters) -> list[PostCard]:
    if not f.interests:
        return cards
    want = set(f.interests)
    return [c for c in cards if set(c.post.interest_tags) & want]


def home_posts(me: User, tab: str, f: HomeFilters) -> list[PostCard]:
    if tab == "suggested":
        return _filter_by_interests(suggested_posts(me), f)
    followed = _filter_by_interests(followed_posts(me), f)
    if tab == "friends":
        return followed
    # All: newest first, plus up to 1 suggested post per 5.
    suggested = _filter_by_interests(suggested_posts(me), f)
    out: list[PostCard] = []
    budget = max(1, len(followed) // 5) if suggested else 0
    for i, c in enumerate(followed):
        out.append(c)
        if (i + 1) % 5 == 0 and suggested and budget:
            out.append(suggested.pop(0))
            budget -= 1
    if budget and suggested:
        # Short feeds still get one suggestion, placed by recency.
        out.append(suggested.pop(0))
        out.sort(key=lambda c: c.post.created_at, reverse=True)
    return out


def matched_on(me: User) -> str:
    from core.fmt import and_list

    return and_list(me.interests)


def filter_events_for_home(me: User, events: list, f: HomeFilters) -> list:
    """When, Price and Near me apply to the tonight strip and flyers."""
    from events.services import _in_when, usual_area

    area = usual_area(me) if f.near_me else None
    out = []
    for e in events:
        if f.when == "tonight" and not _in_when(e, "tonight"):
            continue
        if f.when == "weekend" and not _in_when(e, "weekend"):
            continue
        if f.free and not e.is_free:
            continue
        if area and e.area != area:
            continue
        out.append(e)
    return out


# ---------------------------------------------------------------- actions

def toggle_like(me: User, post: Post) -> tuple[bool, int]:
    if post.liked_by.filter(pk=me.pk).exists():
        post.liked_by.remove(me)
        return False, post.like_count
    post.liked_by.add(me)
    return True, post.like_count


def add_comment(me: User, post: Post, text: str) -> PostComment:
    text = text.strip()
    if not text:
        raise ServiceError("Write a comment first.")
    return PostComment.objects.create(post=post, author=me, text=text[:500])


def post_as_options(me: User) -> list[Club]:
    """Clubs you can post as (you're an officer)."""
    return list(Club.objects.filter(memberships__user=me, memberships__role="officer").order_by("name"))


@dataclass
class NewPost:
    body: str = ""
    link: str = ""
    as_club_id: str = ""
    interest_tags: list[str] = field(default_factory=list)
    club_tag_ids: list[str] = field(default_factory=list)
    event_title: str = ""
    event_start: object | None = None  # datetime
    event_place: str = ""
    capacity: str = ""


def validate_post(data: NewPost) -> dict[str, str]:
    errors: dict[str, str] = {}
    link = data.link.strip()
    if link:
        u = urlparse(link if "://" in link else f"https://{link}")
        if not u.netloc or "." not in u.netloc:
            errors["link"] = "That doesn’t look like a link."
    if not data.body.strip() and not link:
        errors["body"] = "Write something or paste a link."
    if len(data.body) > 2000:
        errors["body"] = "Keep it under 2,000 characters."
    if data.event_title.strip():
        if data.event_start is None:
            errors["when"] = "Pick when it’s happening."
        if not data.event_place.strip():
            errors["where"] = "Pick where it’s happening."
    if data.capacity.strip() and (not data.capacity.strip().isdigit() or int(data.capacity) < 1):
        errors["capacity"] = "Enter a whole number, or leave it blank for no limit."
    return errors


def create_post(me: User, data: NewPost) -> Post:
    from datetime import timedelta

    from events.models import Event

    errors = validate_post(data)
    if errors:
        raise ServiceError(next(iter(errors.values())))
    club = None
    if data.as_club_id:
        club = Club.objects.filter(pk=data.as_club_id).first()
        if not club or not is_officer(me, club):
            raise ServiceError("You can only post as clubs you run.")
    link = data.link.strip()
    if link and "://" not in link:
        link = f"https://{link}"
    with transaction.atomic():
        event = None
        if data.event_title.strip():
            g, icon = EVENT_TYPE_ART["Social"]
            start = data.event_start
            event = Event.objects.create(
                title=data.event_title.strip()[:80], type="Social", start=start, end=start + timedelta(hours=2),
                place=data.event_place.strip(), area=PLACE_AREAS.get(data.event_place.strip(), "Middle"),
                description=data.body.strip()[:500] or data.event_title.strip(), gradient=g, icon=icon,
                capacity=int(data.capacity) if data.capacity.strip() else None,
                host_club=club, host_user=None if club else me,
            )
        post = Post.objects.create(
            author_club=club, author_user=None if club else me, club=club, body=data.body.strip(), link=link,
            interest_tags=data.interest_tags, event=event, officer_post=bool(club),
        )
        tags = Club.objects.filter(pk__in=data.club_tag_ids, memberships__user=me)
        post.club_tags.set(tags)
    return post


def tonight_count_line(me: User) -> str:
    """'CS ’29 · 3 things tonight' / 'Nothing on tonight yet'."""
    from core.fmt import class_year_short, major_short
    from events.services import tonight

    n = len(tonight(me))
    who = " ".join(x for x in [major_short(me.major), class_year_short(me.class_year)] if x)
    tail = f"{n} thing{'s' if n != 1 else ''} tonight" if n else "Nothing on tonight yet"
    return f"{who} · {tail}" if who else tail


def is_today(dt) -> bool:
    return et(dt).date() == today()


# ---------------------------------------------------------------- Home page helpers (spec §11.2)

def flyer_meta(me: User, ev) -> str:
    """'{going} going · {n} friends' when friends are going, else '{host} · {going} going'."""
    from core.fmt import plural
    from events.services import friends_going

    n = len(friends_going(me, ev))
    if n:
        return f"{ev.going_count} going · {plural(n, 'friend')}"
    return f"{ev.host_name} · {ev.going_count} going"


def tonight_events(me: User, f: HomeFilters, limit: int = 10) -> list:
    """Tonight strip: events today starting after now, filtered by When / Price / Near me."""
    from events.services import tonight

    rows = sorted(tonight(me), key=lambda e: e.start)
    return filter_events_for_home(me, rows, f)[:limit]


def friends_flyer(me: User, f: HomeFilters):
    """The soonest upcoming event your friends are going to: (event, friend count) or None."""
    from events.services import friends_going, visible_events

    for ev in filter_events_for_home(me, visible_events(me), f):
        n = len(friends_going(me, ev))
        if n:
            return ev, n
    return None


def next_event_short(ev) -> str:
    """'Saturday 9am · Weekly meetup'."""
    from core.fmt import time_text

    return f"{et(ev.start).strftime('%A')} {time_text(ev.start)} · {ev.title}"


def followed_club_cards(me: User) -> list[tuple[Club, object]]:
    """(club, next event) for each club you follow that has an upcoming event."""
    from clubs.services import my_clubs, next_event

    out = []
    for club in my_clubs(me):
        ev = next_event(club, me)
        if ev is not None:
            out.append((club, ev))
    out.sort(key=lambda pair: pair[1].start)
    return out


def suggested_event(me: User):
    """One event from a club you don't follow: interest-matched first, else the soonest."""
    from core.clock import now
    from events.services import is_going, visible_events

    my_clubs = set(me.memberships.values_list("club_id", flat=True))
    interests = set(me.interests)
    candidates = [
        e for e in visible_events(me)
        if e.host_club_id and e.host_club_id not in my_clubs and e.start > now() and not is_going(me, e)
    ]
    for e in candidates:
        if interests & set(e.host_club.interests):
            return e
    return candidates[0] if candidates else None


def home_listings(me: User, f: HomeFilters, n: int = 2) -> list:
    """The newest available listings that aren't yours (Near me → your usual area)."""
    from events.services import usual_area
    from market.services import MarketFilters, browse

    mf = MarketFilters()
    if f.near_me:
        mf.areas = [usual_area(me)]
    return browse(me, mf)[:n]


def active_banner() -> dict | None:
    from core.constants import SEASONAL_BANNERS

    return next((b for b in SEASONAL_BANNERS if b["active"]), None)


def suggested_banner(me: User, desktop: bool = False) -> str:
    """'Matched on Running, Live music and CS — clubs and posts you don’t follow yet.'"""
    if me.interests:
        lead = f"Matched on {matched_on(me)}"
    else:
        lead = "Popular at BC this week"
    return f"{lead}." if desktop else f"{lead} — clubs and posts you don’t follow yet."
