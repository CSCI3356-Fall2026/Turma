"""Messaging: connections-only threads, unread state, sending, starting chats (spec §8.4, §11.8)."""

from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import transaction

from accounts.models import User
from accounts.services import ServiceError, are_connected, blocked_ids, notify, send_notification_email, student_users
from core.clock import now
from core.fmt import plural

from .models import Message, Thread, ThreadState

NOTIFY_EVERY = timedelta(minutes=10)
CONNECTION_REQUIRED = "You can only message accepted connections."


# ---------------------------------------------------------------- access

def is_participant(me: User, t: Thread) -> bool:
    return t.participants.filter(pk=me.pk).exists()



def other_user(me: User, t: Thread) -> User | None:
    if t.kind == "dm":
        return t.participants.exclude(pk=me.pk).first()
    return None


def can_read_history(me: User, t: Thread) -> bool:
    """A removed connection keeps history; a never-established DM has none to share."""
    if t.kind != "dm" or t.connection_established:
        return True
    other = other_user(me, t)
    return bool(other and are_connected(me, other))


def threads_for(me: User) -> list[Thread]:
    hidden = blocked_ids(me)
    out = []
    for thread in Thread.objects.filter(participants=me).distinct():
        other = other_user(me, thread)
        if other is not None and other.pk in hidden:
            continue
        if not can_read_history(me, thread):
            continue
        if not thread.messages.exists():
            continue
        out.append(thread)
    out.sort(key=last_at, reverse=True)
    return out



def last_message(t: Thread) -> Message | None:
    return t.messages.order_by("-created_at").first()


def last_at(t: Thread):
    m = last_message(t)
    return m.created_at if m else t.created_at


def _state(me: User, t: Thread) -> ThreadState:
    st, _ = ThreadState.objects.get_or_create(thread=t, user=me)
    return st


def unread_count(me: User, t: Thread) -> int:
    st = ThreadState.objects.filter(thread=t, user=me).first()
    qs = t.messages.exclude(sender=me)
    if st and st.last_read_at:
        qs = qs.filter(created_at__gt=st.last_read_at)
    return qs.count()


def unread_thread_count(me: User) -> int:
    """Dock badge / header dot: number of threads with unread messages."""
    return sum(1 for t in threads_for(me) if unread_count(me, t) > 0)


def mark_read(me: User, t: Thread) -> None:
    if not can_read_history(me, t):
        return
    st = _state(me, t)
    st.last_read_at = now()
    st.save(update_fields=["last_read_at"])


def is_muted(me: User, t: Thread) -> bool:
    st = ThreadState.objects.filter(thread=t, user=me).first()
    return bool(st and st.muted)


def set_muted(me: User, t: Thread, muted: bool) -> None:
    st = _state(me, t)
    st.muted = muted
    st.save(update_fields=["muted"])


# ---------------------------------------------------------------- display

@dataclass
class ThreadRow:
    thread: Thread
    title: str
    initials: str
    color: str
    photo_url: str
    verified: bool
    preview: str
    short_preview: str
    unread: int
    filter_kind: str  # "dm" | "group"
    href: str

    @property
    def name(self) -> str:  # lets {% avatar row %} use the title as the photo alt text
        return self.title


def thread_row(me: User, t: Thread) -> ThreadRow:
    from core.fmt import first_name

    m = last_message(t) if can_read_history(me, t) else None
    text = m.text if m else ""
    o = other_user(me, t)
    unread = unread_count(me, t)
    if t.kind == "group":
        names = [u.first for u in t.participants.exclude(pk=me.pk)[:3]]
        title = t.name or ", ".join(names)
        preview = f"{first_name(m.sender.name)}: {text}" if m and m.sender_id != me.pk else text
        return ThreadRow(t, title, "".join(n[0] for n in names[:2]), "c3", "", False, preview, text, unread, "group", f"/messages/{t.pk}")
    title = o.name if o else "Conversation"
    return ThreadRow(
        t, title, o.initials if o else "", o.color if o else "", o.photo_url if o else "", True, text, text, unread,
        "dm", f"/messages/{t.pk}",
    )


def rows_for(me: User, kind: str = "all") -> list[ThreadRow]:
    """Filter direct and group conversations."""
    rows = [thread_row(me, t) for t in threads_for(me)]
    if kind in ("dm", "group"):
        rows = [r for r in rows if r.filter_kind == kind]
    return rows








def member_count(t: Thread) -> int:
    return t.participants.count()



# ---------------------------------------------------------------- permissions

def can_send(me: User, t: Thread) -> tuple[bool, str]:
    """Only participants who remain connected may send messages."""
    if not is_participant(me, t):
        return False, "You’re not part of this conversation."
    others = list(t.participants.exclude(pk=me.pk))
    if not others or student_users().filter(pk__in=[me.pk, *(o.pk for o in others)]).count() != len(others) + 1:
        return False, CONNECTION_REQUIRED
    hidden = blocked_ids(me)
    if any(o.pk in hidden for o in others):
        return False, "You can’t message this person."
    if t.kind == "dm" and others and not are_connected(me, others[0]):
        if not t.connection_established:
            return False, "You’re not connected. Connect to start messaging."
        return False, "You’re no longer connected. Connect again to message."
    if t.kind == "group" and not all(are_connected(me, o) for o in others):
        return False, "You’re no longer connected. Connect again to message."
    return True, ""


# ---------------------------------------------------------------- sending

def send(me: User, t: Thread, text: str) -> Message:
    text = text.strip()
    if not text:
        raise ServiceError("Write a message first.")
    ok, reason = can_send(me, t)
    if not ok:
        raise ServiceError(reason)
    with transaction.atomic():
        msg = Message.objects.create(thread=t, sender=me, text=text[:2000])
        if t.kind == "dm" and not t.connection_established:
            t.connection_established = True
            t.save(update_fields=["connection_established"])
        mark_read(me, t)
        _notify_recipients(me, t, msg)
    return msg


def _notify_recipients(me: User, t: Thread, msg: Message) -> None:
    """In-app: one notification per thread per 10 minutes, not per message. It names the sender
    ("First L.") but never shows the message itself. Emails are sent later by
    send_unread_message_emails(), so only messages still unread after 10 minutes are emailed."""
    text = f"{me.name} sent you a message" if t.kind == "dm" else f"{me.name} sent a message in {t.name}"
    recipients = list(t.participants.exclude(pk=me.pk))
    for r in recipients:
        st = _state(r, t)
        if st.muted:
            continue
        if st.last_notified_at and now() - st.last_notified_at < NOTIFY_EVERY:
            continue
        n = notify(r, "message", text, href=f"/messages/{t.pk}", actor=me, thread=t)
        if n:
            st.last_notified_at = now()
            st.save(update_fields=["last_notified_at"])


# ---------------------------------------------------------------- throttled message emails (spec §8)

EMAIL_AFTER = timedelta(minutes=10)


def _unread_for_email(me: User, cutoff) -> tuple[dict[str, int], dict[str, User], list[tuple[ThreadState | None, Thread, object]]]:
    """Messages to `me` that are unread, at least 10 minutes old and not yet emailed.
    Returns (count per sender id, sender by id, [(state, thread, newest message time)])."""
    hidden = blocked_ids(me)
    counts: dict[str, int] = {}
    senders: dict[str, User] = {}
    covered = []
    for t in Thread.objects.filter(participants=me).distinct():
        if not can_read_history(me, t):
            continue
        st = ThreadState.objects.filter(thread=t, user=me).first()
        if st and st.muted:
            continue
        since = max([d for d in (st and st.last_read_at, st and st.last_emailed_at) if d], default=None)
        msgs = t.messages.exclude(sender=me).exclude(sender_id__in=hidden).filter(created_at__lte=cutoff)
        if since:
            msgs = msgs.filter(created_at__gt=since)
        newest = None
        for m in msgs.select_related("sender"):
            counts[m.sender_id] = counts.get(m.sender_id, 0) + 1
            senders[m.sender_id] = m.sender
            newest = m.created_at if newest is None or m.created_at > newest else newest
        if newest:
            covered.append((st, t, newest))
    return counts, senders, covered


def message_email(counts: dict[str, int], senders: dict[str, User]) -> tuple[str, str]:
    """'You have N new messages', grouped by sender ("First L." only), never the message text."""
    total = sum(counts.values())
    subject = f"You have {plural(total, 'new message')} on Turma"
    order = sorted(counts, key=lambda pk: (-counts[pk], senders[pk].name))
    lines = [f"  • {plural(counts[pk], 'message')} from {senders[pk].name}" for pk in order]
    body = (f"You have {plural(total, 'new message')}:\n\n" + "\n".join(lines)
            + f"\n\nRead them on Turma: {settings.SITE_URL}/messages")
    return subject, body


def send_unread_message_emails() -> int:
    """Run on a schedule (`manage.py send_message_emails`). Emails each student who chose Email or
    Both for messages about messages still unread after 10 minutes, one email grouped by sender.
    Reading a chat within 10 minutes means no email; no message is ever emailed twice.
    Returns how many emails were sent."""
    cutoff = now() - EMAIL_AFTER
    sent = 0
    for me in User.objects.filter(notify_messages__in=["email", "both"], is_active=True):
        counts, senders, covered = _unread_for_email(me, cutoff)
        if not counts:
            continue
        subject, body = message_email(counts, senders)
        if not send_notification_email(me, subject, body):
            continue
        sent += 1
        for st, t, newest in covered:
            st = st or _state(me, t)
            st.last_emailed_at = newest
            st.save(update_fields=["last_emailed_at"])
    return sent


# ---------------------------------------------------------------- starting chats

def start_chat(me: User, kind: str, user_ids: list[str], name: str = "") -> Thread:
    """New chat: DM = exactly one connection (reuses an existing DM); group = 2+ connections + name."""
    users = list(User.objects.filter(pk__in=user_ids).exclude(pk=me.pk))
    hidden = blocked_ids(me)
    eligible = student_users().filter(pk__in=[me.pk, *(u.pk for u in users)]).count() == len(users) + 1
    if not eligible or any(u.pk in hidden or not are_connected(me, u) for u in users) or len(users) != len(set(user_ids)):
        raise ServiceError(CONNECTION_REQUIRED)
    if kind == "dm":
        if len(users) != 1:
            raise ServiceError("Pick one person for a direct message.")
        return dm_with(me, users[0])
    if len(users) < 2:
        raise ServiceError("Pick at least two people for a group chat.")
    if not name.strip():
        raise ServiceError("Give the group chat a name.")
    with transaction.atomic():
        t = Thread.objects.create(kind="group", name=name.strip()[:80], created_by=me)
        t.participants.add(me, *users)
    return t


def dm_with(me: User, other: User) -> Thread:
    if (student_users().filter(pk__in=[me.pk, other.pk]).count() != 2
            or other.pk in blocked_ids(me) or not are_connected(me, other)):
        raise ServiceError(CONNECTION_REQUIRED)
    existing = Thread.objects.filter(kind="dm", participants=me).filter(participants=other).first()
    if existing:
        if not existing.connection_established:
            existing.connection_established = True
            existing.save(update_fields=["connection_established"])
        return existing
    with transaction.atomic():
        t = Thread.objects.create(kind="dm", connection_established=True)
        t.participants.add(me, other)
    return t


def existing_dm(me: User, other: User) -> Thread | None:
    return Thread.objects.filter(kind="dm", participants=me).filter(participants=other).first()














def recent_contacts(me: User) -> list[User]:
    """Connections, most recently messaged first (New chat picker)."""
    from accounts.services import friends

    people = list(friends(me))
    last: dict[str, object] = {}
    for t in Thread.objects.filter(kind__in=["dm", "group"], participants=me):
        when = last_at(t)
        for u in t.participants.exclude(pk=me.pk):
            if u.pk not in last or when > last[u.pk]:  # type: ignore[operator]
                last[u.pk] = when
    epoch = now() - timedelta(days=3650)
    people.sort(key=lambda u: (last.get(u.pk, epoch), ), reverse=True)
    return people







# ---------------------------------------------------------------- page helpers (Messages / Connections views)

def reply_hint(u: User) -> str:
    """Thread header: '~1h', '~20m', '~2h', '~1d' from reply_minutes ('' if unknown)."""
    m = u.reply_minutes
    if not m:
        return ""
    if m < 60:
        return f"~{m}m"
    if m < 1440:
        return f"~{round(m / 60)}h"
    return f"~{round(m / 1440)}d"


def reply_phrase(u: User) -> str:
    """Toast after the first message: 'about an hour', 'about 2 hours', 'about 20 minutes'."""
    m = u.reply_minutes
    if not m:
        return ""
    if m < 60:
        return f"about {m} minute{'' if m == 1 else 's'}"
    h = round(m / 60)
    if h < 24:
        return "about an hour" if h == 1 else f"about {h} hours"
    d = round(m / 1440)
    return "about a day" if d == 1 else f"about {d} days"


def connected_since(me: User, other: User):
    """When the connection with `other` was accepted (None if not connected)."""
    from accounts.models import Connection
    from accounts.services import connection_with

    c = connection_with(me, other)
    return c.accepted_at if c and c.status == Connection.ACCEPTED else None
