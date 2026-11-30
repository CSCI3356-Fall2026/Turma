"""Rank clubs and events using the viewer's existing profile interests."""

from django.db.models import Case, Value, When

from accounts.models import User
from clubs.models import Club
from clubs.services import directory
from core.clock import now
from core.interests import THEME_OF, theme_overlap
from events.models import Event
from events.services import visible_events

RECOMMENDATION_LIMIT = 3


def recommended_events(viewer: User) -> list[Event]:
    candidates = list(
        visible_events(viewer).filter(start__gt=now())
        .exclude(created_by=viewer)
        .exclude(rsvps__user=viewer)
        .exclude(waitlist__user=viewer)
    )
    interests = set(viewer.interests or [])
    scored = []
    for event in candidates:
        tags = set(event.interest_tags)
        exact = len(interests & tags)
        related = theme_overlap(interests, tags)
        if exact or related:
            scored.append((exact, related, event))

    # The candidate list is already ordered by start time, which breaks score ties.
    scored.sort(key=lambda match: (match[0], match[1]), reverse=True)
    matches = [event for _, _, event in scored]
    return (matches or candidates)[:RECOMMENDATION_LIMIT]


def recommended_clubs(viewer: User) -> list[Club]:
    themes = {THEME_OF[interest] for interest in viewer.interests or [] if interest in THEME_OF}
    candidates = (
        directory()
        .exclude(memberships__user=viewer)
        .exclude(join_requests__user=viewer)
        .annotate(matches_theme=Case(When(category__in=themes, then=Value(1)), default=Value(0)))
        .order_by("-matches_theme", "-member_count", "name", "pk")
    )
    return list(candidates[:RECOMMENDATION_LIMIT])
