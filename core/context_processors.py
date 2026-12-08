"""Shared context for the shells (tab bar, sidebar, top bar, notifications, message dock).

Values are lazy: a page that never renders the dock never runs the dock queries.
"""

from functools import cached_property

from django.http import HttpRequest

from core.constants import REPORT_REASONS, SAFETY_TIPS


def _active(path: str) -> tuple[str, str]:
    if path.startswith("/profile"):
        return "profile", "profile"
    if path.startswith("/dashboard"):  # no tab bar slot: reached from the account menu on mobile
        return "profile", "dashboard"
    if path.startswith("/settings"):
        return "settings", "settings"
    if path.startswith("/connections"):
        return "connections", "connections"
    if path.startswith("/messages"):
        return "messages", "messages"
    if path.startswith("/events"):
        return "events", "events"
    if path.startswith("/calendar"):  # no tab bar slot: reached from My Events on mobile
        return "events", "calendar"
    if path.startswith("/market"):
        return "market", "market"
    if path.startswith("/clubs"):
        return "clubs", "clubs"
    if path == "/" or path.startswith("/post"):
        return "home", "home"
    return "", ""



class Shell:
    def __init__(self, request: HttpRequest):
        self.request = request
        self.user = request.user
        self.tab, self.side = _active(request.path)
        self.theme = ""
        self.show_dock = not (request.path.startswith(("/messages", "/connections")) or request.path.endswith("/chat"))

    @cached_property
    def unread_notifications(self) -> int:
        """Bell badge: my unread notifications, recounted on every page load."""
        from accounts.services import unread_notification_count

        return unread_notification_count(self.user)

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
