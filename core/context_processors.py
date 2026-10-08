"""Shared context for the shells (tab bar, sidebar, top bar, notifications, message dock).

Values are lazy: a page that never renders the dock never runs the dock queries.
"""

from functools import cached_property

from django.http import HttpRequest

from core.constants import REPORT_REASONS, SAFETY_TIPS, TRENDING


def _active(path: str, from_market: bool) -> tuple[str, str]:
    """(mobile tab, sidebar item) per route (spec §6)."""
    if path.startswith("/events"):
        return "events", "events"
    if path.startswith("/market"):
        return "market", "market"
    if path.startswith("/clubs"):
        return "clubs", "clubs"
    if path.startswith("/calendar"):
        return "", "calendar"
    if path.startswith("/search"):
        return "", ""
    if path.startswith("/profile"):
        return "home", "profile"
    if path.startswith("/u/"):
        return ("market" if from_market else "home"), ""
    if path.startswith(("/messages", "/connections", "/settings")):
        return "home", ""
    if path == "/" or path.startswith("/post"):
        return "home", "home"
    return "", ""


class Shell:
    def __init__(self, request: HttpRequest):
        self.request = request
        self.user = request.user
        from_market = request.GET.get("from") == "market"
        self.tab, self.side = _active(request.path, from_market)
        self.theme = "mkt" if (request.path.startswith("/market") or (request.path.startswith("/u/") and from_market)) else ""
        self.show_dock = not request.path.startswith(("/messages", "/connections"))

    @cached_property
    def has_unseen(self) -> bool:
        from accounts.services import has_unseen_notifications

        return has_unseen_notifications(self.user)

    @cached_property
    def notifications(self):
        from accounts.services import recent_notifications

        return recent_notifications(self.user)

    @cached_property
    def dock_rows(self):
        from messaging.services import rows_for

        return rows_for(self.user)

    @cached_property
    def unread_threads(self) -> int:
        return sum(1 for r in self.dock_rows if r.unread)

    @cached_property
    def pending_requests(self) -> int:
        from accounts.services import received_requests

        return received_requests(self.user).count()

    @cached_property
    def officer_clubs(self):
        from clubs.services import officer_clubs

        return list(officer_clubs(self.user))

    trending = TRENDING


def shell(request: HttpRequest) -> dict:
    ctx = {
        "fail_mode": getattr(request, "fail_mode", False),
        "offline": getattr(request, "offline", False),
        "report_reasons": REPORT_REASONS,
        "safety_tips": SAFETY_TIPS,
    }
    if request.user.is_authenticated:
        ctx["shell"] = Shell(request)
        ctx["me"] = request.user
    return ctx
