"""Messaging: connections-only threads, unread state, sending, starting chats (spec §8.4, §11.8)."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from django.conf import settings
from django.db import IntegrityError, transaction

from accounts.models import User
from accounts.services import ServiceError, are_connected, blocked_ids, connected_ids, notify, queue_notification_email, student_users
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
    """Dock badge / header dot: number of conversations (club chats included) with unread messages."""
    return sum(1 for r in rows_for(me) if r.unread)


def mark_read(me: User, t: Thread) -> None:
    if not can_read_history(me, t):
        return
    st = _state(me, t)
    st.last_read_at = now()
    st.save(update_fields=["last_read_at"])


def seen_by_other(me: User, t: Thread) -> bool:
    """Direct chats: the latest message is mine and the other student has opened the chat since.
    (Group chats don't show "Seen".)"""
    if t.kind != "dm":
        return False
    last = last_message(t)
    other = other_user(me, t)
    if not last or last.sender_id != me.pk or other is None:
        return False
    st = ThreadState.objects.filter(thread=t, user=other).first()
    return bool(st and st.last_read_at and st.last_read_at >= last.created_at)


def receipt(me: User, t: Thread) -> str:
    """Status under my latest message in a direct chat: "Read" once the other student has opened the
    chat since I sent it, otherwise "Delivered" (it is saved and waiting in their inbox). Empty when
    the latest message isn't mine, or in group chats."""
    if t.kind != "dm":
        return ""
    last = last_message(t)
    if not last or last.sender_id != me.pk or last.system:
        return ""
    return "Read" if seen_by_other(me, t) else "Delivered"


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
    thread: Thread | None  # None for a club chat, which lives in the clubs app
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
    last_at: datetime | None = None  # last visible message, for the time in the desktop list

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
        return ThreadRow(t, title, "".join(n[0] for n in names[:2]), "c3", "", False, preview, text, unread, "group",
                         f"/messages/{t.pk}", m.created_at if m else None)
    title = o.name if o else "Conversation"
    return ThreadRow(
        t, title, o.initials if o else "", o.color if o else "", o.photo_url if o else "", True, text, text, unread,
        "dm", f"/messages/{t.pk}", m.created_at if m else None,
    )


def club_rows(me: User) -> list[ThreadRow]:
    """The chats of clubs I'm in, as inbox rows. Clicking one opens the club chat page (issue #58)."""
    from core.fmt import first_name
    from clubs.models import Membership

    hidden = blocked_ids(me)
    rows = []
    for ms in Membership.objects.filter(user=me).select_related("club"):
        club = ms.club
        msgs = club.chat_messages.exclude(sender_id__in=hidden)
        m = msgs.select_related("sender").last()
        if m is None:
            continue
        unread = msgs.exclude(sender=me)
        if ms.chat_read_at:
            unread = unread.filter(created_at__gt=ms.chat_read_at)
        preview = m.text if m.sender_id == me.pk else f"{first_name(m.sender.name)}: {m.text}"
        rows.append(ThreadRow(None, club.name, club.initials, club.color, club.photo_url, False, preview, m.text,
                              unread.count(), "group", f"/clubs/{club.pk}/chat", m.created_at))
    return rows


def rows_for(me: User, kind: str = "all") -> list[ThreadRow]:
    """Filter direct, group and club conversations, newest first."""
    rows = [thread_row(me, t) for t in threads_for(me)] + club_rows(me)
    rows.sort(key=lambda r: r.last_at or r.thread.created_at, reverse=True)
    if kind in ("dm", "group"):
        rows = [r for r in rows if r.filter_kind == kind]
    return rows








def member_count(t: Thread) -> int:
    return t.participants.count()



# ---------------------------------------------------------------- permissions

def can_send(me: User, t: Thread) -> tuple[bool, str]:
    """DMs require a connection to the other student. Groups require one connection in the chat."""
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
    if t.kind == "group" and connected_ids(me).isdisjoint(o.pk for o in others):
        return False, "Connect with at least one group member to send messages."
    return True, ""


# ---------------------------------------------------------------- sending

def send(me: User, t: Thread, text: str, listing=None) -> Message:
    """Send a message. `listing` tags it as being about a marketplace listing (Message seller)."""
    text = text.strip()
    if not text:
        raise ServiceError("Write a message first.")
    with transaction.atomic():
        # Checked inside the transaction that writes the message, so a connection removed or a block
        # added just before sending is honored.
        ok, reason = can_send(me, t)
        if not ok:
            raise ServiceError(reason)
        msg = Message.objects.create(thread=t, sender=me, text=text[:2000], listing=listing)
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


@dataclass
class PendingThread:
    """Unread, not-yet-emailed messages in one chat, and the marker this run saw for it."""
    state: ThreadState
    seen_emailed_at: object  # last_emailed_at when selected; the claim only succeeds if unchanged
    newest: object           # newest message covered; becomes the new last_emailed_at
    counts: dict[str, int]   # sender id -> number of messages


def _unread_for_email(me: User, cutoff) -> tuple[list[PendingThread], dict[str, User]]:
    """Messages to `me` that are unread, at least 10 minutes old and not yet emailed, per chat."""
    hidden = blocked_ids(me)
    senders: dict[str, User] = {}
    pending = []
    for t in Thread.objects.filter(participants=me).distinct():
        if not can_read_history(me, t):
            continue
        st = _state(me, t)
        if st.muted:
            continue
        since = max([d for d in (st.last_read_at, st.last_emailed_at) if d], default=None)
        msgs = t.messages.exclude(sender=me).exclude(sender_id__in=hidden).filter(created_at__lte=cutoff)
        if since:
            msgs = msgs.filter(created_at__gt=since)
        counts: dict[str, int] = {}
        newest = None
        for m in msgs.select_related("sender"):
            counts[m.sender_id] = counts.get(m.sender_id, 0) + 1
            senders[m.sender_id] = m.sender
            newest = m.created_at if newest is None or m.created_at > newest else newest
        if newest:
            pending.append(PendingThread(st, st.last_emailed_at, newest, counts))
    return pending, senders


def _claim(p: PendingThread) -> bool:
    """Atomically mark these messages as emailed. Fails if another run already claimed them, so
    two overlapping runs can never both email the same messages."""
    rows = ThreadState.objects.filter(pk=p.state.pk)
    rows = rows.filter(last_emailed_at=p.seen_emailed_at) if p.seen_emailed_at else rows.filter(last_emailed_at__isnull=True)
    return rows.update(last_emailed_at=p.newest) == 1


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
    """Run on a schedule (`manage.py send_notification_emails`). Emails each student who chose Email
    or Both for messages about messages still unread after 10 minutes, one email grouped by sender.

    Per student, the chats are claimed and the email is queued in one transaction: either both
    happen or neither does. Only chats this run claimed go in the email, so overlapping runs never
    email a message twice, and a failed send is retried from the email queue rather than lost.
    Returns how many emails were queued."""
    cutoff = now() - EMAIL_AFTER
    queued = 0
    for me in User.objects.filter(notify_messages__in=["email", "both"], is_active=True):
        pending, senders = _unread_for_email(me, cutoff)
        if not pending:
            continue
        with transaction.atomic():
            counts: dict[str, int] = {}
            for p in pending:
                if _claim(p):
                    for sender_id, n in p.counts.items():
                        counts[sender_id] = counts.get(sender_id, 0) + n
            if not counts:
                continue
            subject, body = message_email(counts, senders)
            if queue_notification_email(me, subject, body) is None:
                transaction.set_rollback(True)  # no BC address: leave the messages unclaimed
                continue
            queued += 1
    return queued


# ---------------------------------------------------------------- leaving group chats

def leave_group(me: User, t: Thread) -> bool:
    """Leave a group chat. The others see "{name} left the group". Follows the same rules as account
    deletion: if fewer than two people would remain, the chat is dissolved; if the creator leaves,
    ownership passes to the member who has been in the chat longest. Returns True if dissolved."""
    if t.kind != "group":
        raise ServiceError("Only group chats can be left.")
    if not is_participant(me, t):
        raise ServiceError("You’re not part of this conversation.")
    with transaction.atomic():
        t.participants.remove(me)
        ThreadState.objects.filter(thread=t, user=me).delete()
        remaining = list(
            t.participants.through.objects.filter(thread_id=t.pk).order_by("pk").values_list("user_id", flat=True)
        )
        if len(remaining) < 2:
            t.delete()
            return True
        if t.created_by_id == me.pk:
            t.created_by_id = remaining[0]
            t.save(update_fields=["created_by"])
        Message.objects.create(thread=t, sender=me, text=f"{me.name} left the group", system="left")
    return False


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


def dm_key(a: User, b: User) -> str:
    """The unique key for the direct chat between two students: both IDs, sorted."""
    return "|".join(sorted([a.pk, b.pk]))


def dm_with(me: User, other: User) -> Thread:
    """The one direct chat between two accepted connections, created on first use.

    `dm_key` is unique, so if both students start the chat at the same moment, the database rejects
    the second insert and that request reuses the chat the first one created."""
    if (student_users().filter(pk__in=[me.pk, other.pk]).count() != 2
            or other.pk in blocked_ids(me) or not are_connected(me, other)):
        raise ServiceError(CONNECTION_REQUIRED)
    existing = existing_dm(me, other)
    if existing is None:
        try:
            with transaction.atomic():
                existing = Thread.objects.create(kind="dm", connection_established=True, dm_key=dm_key(me, other))
                existing.participants.add(me, other)
            return existing
        except IntegrityError:  # the other student created it a moment ago
            existing = Thread.objects.get(dm_key=dm_key(me, other))
    updates = []
    if not existing.connection_established:
        existing.connection_established = True
        updates.append("connection_established")
    if existing.dm_key is None and not Thread.objects.filter(dm_key=dm_key(me, other)).exists():
        existing.dm_key = dm_key(me, other)  # older chat created before keys existed
        updates.append("dm_key")
    if updates:
        existing.save(update_fields=updates)
    return existing


def existing_dm(me: User, other: User) -> Thread | None:
    keyed = Thread.objects.filter(dm_key=dm_key(me, other)).first()
    if keyed:
        return keyed
    return Thread.objects.filter(kind="dm", participants=me).filter(participants=other).order_by("created_at").first()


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
