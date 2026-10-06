from .models import Student

# Which sidebar / tab-bar item is highlighted, based on the URL name.
SECTIONS = [
    ("home", ("home", "post-")),
    ("calendar", ("calendar",)),
    ("events", ("event",)),
    ("market", ("market", "listing")),
    ("clubs", ("club",)),
    ("messages", ("messages", "thread", "connection", "chat")),
    ("profile", ("profile", "student")),
    ("settings", ("settings",)),
]


def current_student():
    """There is no login in this class project, so one seeded student is 'you'."""
    return Student.objects.filter(is_current=True).first()


def shell(request):
    """Data every page needs for the shared chrome (sidebar, notifications, messages dock)."""
    me = current_student()
    match = getattr(request, "resolver_match", None)
    url_name = (match.url_name or "") if match else ""
    section = next((s for s, prefixes in SECTIONS if url_name.startswith(prefixes)), "")
    if not me:
        return {"section": section}
    threads = me.threads.all()[:4]
    return {
        "me": me,
        "section": section,
        "notifications": me.notifications.all()[:6],
        "unread_notifications": me.notifications.filter(unread=True).count(),
        "dock_threads": [(t, t.title_for(me), t.avatar_for(me)) for t in threads],
        "dock_unread": sum(t.unread for t in me.threads.all()),
        "pending_requests": me.received_connections.filter(accepted=False).count(),
    }
