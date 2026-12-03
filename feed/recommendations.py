"""Rank clubs and events using the viewer's existing profile interests."""

from django.db.models import Case, Count, F, OuterRef, Subquery, Value, When
from django.db.models.functions import Coalesce

from accounts.models import User
from clubs.models import Club
from clubs.services import directory
from core.clock import now
from core.interests import THEME_OF, theme_overlap
from events.models import RSVP, Event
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


def popular_clubs(viewer: User) -> list[Club]:
    """Clubs the viewer can still join, ranked by members + hosted events + RSVPs to those events."""
    # host_club_id is a plain column, not a foreign key, so count hosted events with subqueries.
    hosted = Event.objects.filter(host_club_id=OuterRef("pk")).order_by().values("host_club_id")
    rsvps = RSVP.objects.filter(event__host_club_id=OuterRef("pk")).order_by().values("event__host_club_id")
    candidates = (
        directory()
        .exclude(memberships__user=viewer)
        .exclude(join_requests__user=viewer)
        .annotate(
            event_count=Coalesce(Subquery(hosted.annotate(n=Count("pk")).values("n")), 0),
            rsvp_count=Coalesce(Subquery(rsvps.annotate(n=Count("pk")).values("n")), 0),
        )
        .annotate(popularity=F("member_count") + F("event_count") + F("rsvp_count"))
        .order_by("-popularity", "name", "pk")
    )
    return list(candidates[:RECOMMENDATION_LIMIT])
