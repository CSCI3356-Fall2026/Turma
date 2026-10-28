"""Student homepage feed, interest filters, posts, likes and comments."""
from dataclasses import dataclass, field
from urllib.parse import urlparse

from accounts.models import User
from accounts.services import ServiceError, blocked_ids, connected_ids
from core.constants import FILTER_INTERESTS
from .models import Post, PostComment


@dataclass
class HomeFilters:
    interests: list[str] = field(default_factory=list)

    @property
    def active(self) -> bool:
        return bool(self.interests)

    def caption(self) -> str:
        return f"{' · '.join(self.interests)} active" if self.interests else ""

    def as_dict(self) -> dict:
        return {"interests": self.interests}

    @classmethod
    def from_dict(cls, data: dict | None) -> "HomeFilters":
        data = data or {}
        return cls(interests=[i for i in data.get("interests", []) if i in FILTER_INTERESTS])


@dataclass
class PostCard:
    post: Post
    meta: str = ""
    suggested: bool = False
    liked: bool = False
    like_count: int = 0
    comment_count: int = 0

    @property
    def author_href(self) -> str:
        return f"/u/{self.post.author_user_id}"


def card(me: User, post: Post, *, meta: str = "", suggested: bool = False) -> PostCard:
    return PostCard(post=post, meta=meta, suggested=suggested,
        liked=post.liked_by.filter(pk=me.pk).exists(),
        like_count=post.like_count, comment_count=post.comment_count)


def visible_posts(me: User):
    return Post.objects.select_related("author_user").exclude(author_user__in=blocked_ids(me))


def home_posts(me: User, tab: str, filters: HomeFilters) -> list[PostCard]:
    friends = connected_ids(me) | {me.pk}
    mine = set(me.interests)
    followed, suggested = [], []
    for post in visible_posts(me):
        if filters.interests and not set(post.interest_tags) & set(filters.interests):
            continue
        if post.author_user_id in friends:
            followed.append(card(me, post, meta="Friend" if post.author_user_id != me.pk else ""))
        elif not mine or mine & set(post.interest_tags):
            suggested.append(card(me, post, meta="Suggested", suggested=True))
    if tab == "friends":
        return followed
    if tab == "suggested":
        return suggested
    # Preserve the All tab's light suggestion mix: one suggestion per five followed posts.
    out = []
    budget = max(1, len(followed) // 5) if suggested else 0
    for index, item in enumerate(followed):
        out.append(item)
        if (index + 1) % 5 == 0 and suggested and budget:
            out.append(suggested.pop(0))
            budget -= 1
    if budget and suggested:
        out.append(suggested[0])
        out.sort(key=lambda item: item.post.created_at, reverse=True)
    return out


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


@dataclass
class NewPost:
    body: str = ""
    link: str = ""
    interest_tags: list[str] = field(default_factory=list)


def validate_post(data: NewPost) -> dict[str, str]:
    errors = {}
    link = data.link.strip()
    if link:
        url = urlparse(link if "://" in link else f"https://{link}")
        if url.scheme not in ("http", "https") or not url.netloc or "." not in url.netloc:
            errors["link"] = "That doesn’t look like a link."
    if not data.body.strip() and not link:
        errors["body"] = "Write something or paste a link."
    if len(data.body) > 2000:
        errors["body"] = "Keep it under 2,000 characters."
    return errors


def create_post(me: User, data: NewPost) -> Post:
    errors = validate_post(data)
    if errors:
        raise ServiceError(next(iter(errors.values())))
    link = data.link.strip()
    if link and "://" not in link:
        link = f"https://{link}"
    return Post.objects.create(author_user=me, body=data.body.strip(), link=link,
        interest_tags=[i for i in data.interest_tags if i in FILTER_INTERESTS])
