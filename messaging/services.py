"""Messaging: connections-only threads, unread state, sending, starting chats (spec §8.4, §11.8)."""

from dataclasses import dataclass
from datetime import timedelta

from django.db import transaction
from django.db.models import Q

from accounts.models import User
from accounts.services import ServiceError, are_connected, blocked_ids, notify
from clubs.models import Club
from core.clock import now

from .models import Message, Thread, ThreadState

NOTIFY_EVERY = timedelta(minutes=10)


# ---------------------------------------------------------------- access

def is_participant(me: User, t: Thread) -> bool:
    if t.is_group_chat:
        return bool(t.club_id) and t.club.memberships.filter(user=me).exists()
    return t.participants.filter(pk=me.pk).exists()


def other_user(me: User, t: Thread) -> User | None:
    if t.kind in ("dm", "market"):
        return t.participants.exclude(pk=me.pk).first()
    return None


def threads_for(me: User) -> list[Thread]:
    my_clubs = list(me.memberships.values_list("club_id", flat=True))
    qs = (
        Thread.objects.filter(Q(participants=me) | Q(kind="club", inquiry=False, club_id__in=my_clubs))
        .distinct()
        .select_related("club", "listing")
    )
    hidden = blocked_ids(me)
    out = []
    for t in qs:
        o = other_user(me, t)
        if o is not None and o.pk in hidden:
            continue
        if not t.messages.exists() and t.kind != "club":
            continue  # empty draft threads stay hidden until the first message
        out.append(t)
    out.sort(key=lambda t: last_at(t), reverse=True)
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
    filter_kind: str  # "market" | "club" | "dm"
    href: str

    @property
    def is_club(self) -> bool:
        return self.filter_kind == "club"

    @property
    def name(self) -> str:  # lets {% avatar row %} use the title as the photo alt text
        return self.title


def thread_row(me: User, t: Thread) -> ThreadRow:
    from core.fmt import first_name, price_text

    m = last_message(t)
    text = m.text if m else ""
    o = other_user(me, t)
    unread = unread_count(me, t)
    if t.kind == "club":
        club = t.club
        title = f"{club.short_name} chat" if t.is_group_chat else club.name
        preview = f"{first_name(m.sender.name)}: “{text}”" if m and m.sender_id != me.pk else (f"You: {text}" if m else "")
        short = f"{unread} new" if unread else text
        return ThreadRow(t, title, club.initials, club.color, "", False, preview, short, unread, "club", f"/messages/{t.pk}")
    if t.kind == "market":
        item = t.listing
        title = o.name if o else "Market"
        preview = f"{item.title} · “{text}”" if item else text
        short = f"{item.title} {price_text(item.price)}" if item else text
        return ThreadRow(
            t, title, o.initials if o else "", o.color if o else "", o.photo_url if o else "", True, preview, short, unread,
            "market", f"/messages/{t.pk}",
        )
    if t.kind == "group":
        names = [u.first for u in t.participants.exclude(pk=me.pk)[:3]]
        title = t.name or ", ".join(names)
        preview = f"{first_name(m.sender.name)}: {text}" if m and m.sender_id != me.pk else text
        return ThreadRow(t, title, "".join(n[0] for n in names[:2]), "c3", "", False, preview, text, unread, "dm", f"/messages/{t.pk}")
    title = o.name if o else "Conversation"
    return ThreadRow(
        t, title, o.initials if o else "", o.color if o else "", o.photo_url if o else "", True, text, text, unread,
        "dm", f"/messages/{t.pk}",
    )


def rows_for(me: User, kind: str = "all") -> list[ThreadRow]:
    """kind: all | market | club. DM and group threads only show under All."""
    rows = [thread_row(me, t) for t in threads_for(me)]
    if kind in ("market", "club"):
        rows = [r for r in rows if r.filter_kind == kind]
    return rows


def counts(me: User) -> dict[str, int]:
    rows = rows_for(me)
    return {
        "market": sum(1 for r in rows if r.filter_kind == "market"),
        "club": sum(1 for r in rows if r.filter_kind == "club"),
    }


def market_role(me: User, t: Thread) -> str:
    """'seller' | 'buyer' | ''."""
    if t.kind != "market" or not t.listing_id:
        return ""
    return "seller" if t.listing.seller_id == me.pk else "buyer"


def member_count(t: Thread) -> int:
    if t.club_id and t.is_group_chat:
        return t.club.member_count
    return t.participants.count()


# ---------------------------------------------------------------- permissions

def can_send(me: User, t: Thread) -> tuple[bool, str]:
    """Messaging is connections-only, except club group chats (members) and club inquiries."""
    if not is_participant(me, t):
        return False, "You’re not part of this conversation."
    if t.kind == "club":
        return True, ""
    others = list(t.participants.exclude(pk=me.pk))
    hidden = blocked_ids(me)
    if any(o.pk in hidden for o in others):
        return False, "You can’t message this person."
    if t.kind in ("dm", "market") and others and not are_connected(me, others[0]):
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
        mark_read(me, t)
        if t.kind != "club" or t.inquiry:
            _notify_recipients(me, t, msg)
    return msg


def _notify_recipients(me: User, t: Thread, msg: Message) -> None:
    """One notification per thread per 10 minutes, not per message."""
    recipients = list(t.participants.exclude(pk=me.pk))
    for r in recipients:
        st = _state(r, t)
        if st.muted:
            continue
        if st.last_notified_at and now() - st.last_notified_at < NOTIFY_EVERY:
            continue
        snippet = msg.text if len(msg.text) <= 60 else msg.text[:57] + "…"
        if t.kind == "market" and t.listing and t.listing.seller_id == r.pk:
            n = notify(r, "market_inquiry", f"{me.first} asked about {t.listing.title}: “{snippet}”",
                       href=f"/messages/{t.pk}", actor=me, thread=t)
        else:
            meta = "Market message" if t.kind == "market" else "Message"
            n = notify(r, "message", f"{me.first}: “{snippet}”", href=f"/messages/{t.pk}", actor=me, thread=t, meta=meta)
        if n:
            st.last_notified_at = now()
            st.save(update_fields=["last_notified_at"])


# ---------------------------------------------------------------- starting chats

def start_chat(me: User, kind: str, user_ids: list[str], name: str = "") -> Thread:
    """New chat: DM = exactly one connection (reuses an existing DM); group = 2+ connections + name."""
    users = list(User.objects.filter(pk__in=user_ids).exclude(pk=me.pk))
    if any(not are_connected(me, u) for u in users) or len(users) != len(set(user_ids)):
        raise ServiceError("You can only message accepted connections.")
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
    if not are_connected(me, other):
        raise ServiceError(f"Message unlocks after {other.first} accepts.")
    existing = Thread.objects.filter(kind="dm", participants=me).filter(participants=other).first()
    if existing:
        return existing
    with transaction.atomic():
        t = Thread.objects.create(kind="dm")
        t.participants.add(me, other)
    return t


def existing_dm(me: User, other: User) -> Thread | None:
    return Thread.objects.filter(kind="dm", participants=me).filter(participants=other).first()


def market_thread(me: User, listing) -> tuple[Thread, bool]:
    """Opens or creates the market thread with the seller. Returns (thread, created)."""
    if listing.seller_id == me.pk:
        raise ServiceError("This is your listing.")
    if not are_connected(me, listing.seller):
        raise ServiceError(f"Messaging opens once {listing.seller.first} accepts.")
    t = Thread.objects.filter(kind="market", listing=listing, participants=me).first()
    if t:
        return t, False
    with transaction.atomic():
        t = Thread.objects.create(kind="market", listing=listing)
        t.participants.add(me, listing.seller)
    return t, True


def club_inquiry(me: User, club: Club) -> Thread:
    """Club 'Message': an inquiry thread with the club's officers (allowed for any student)."""
    t = Thread.objects.filter(kind="club", inquiry=True, club=club, participants=me).first()
    if t:
        return t
    officers = [m.user for m in club.memberships.filter(role="officer").select_related("user")]
    with transaction.atomic():
        t = Thread.objects.create(kind="club", inquiry=True, club=club, name=club.name)
        t.participants.add(me, *[o for o in officers if o.pk != me.pk])
    return t


def ensure_group_thread(club: Club) -> Thread:
    t = Thread.objects.filter(kind="club", inquiry=False, club=club).first()
    if t:
        return t
    return Thread.objects.create(kind="club", club=club, name=f"{club.short_name} chat")


def group_chat_for(me: User, club: Club) -> Thread:
    if not club.memberships.filter(user=me).exists():
        raise ServiceError("The group chat is members only.")
    if not club.has_group_chat:
        return club_inquiry(me, club)
    return ensure_group_thread(club)


def recent_contacts(me: User) -> list[User]:
    """Connections, most recently messaged first (New chat picker)."""
    from accounts.services import friends

    people = list(friends(me))
    last: dict[str, object] = {}
    for t in Thread.objects.filter(kind__in=["dm", "group", "market"], participants=me):
        when = last_at(t)
        for u in t.participants.exclude(pk=me.pk):
            if u.pk not in last or when > last[u.pk]:  # type: ignore[operator]
                last[u.pk] = when
    epoch = now() - timedelta(days=3650)
    people.sort(key=lambda u: (last.get(u.pk, epoch), ), reverse=True)
    return people


QUICK_REPLIES_BUYER = ["Still available?", "Lowest price?"]
QUICK_REPLIES_SELLER = ["Suggest another time"]


def quick_replies(me: User, t: Thread) -> list[dict[str, str]]:
    """Chips under market threads. 'label' is shown, 'text' is inserted into the input."""
    role = market_role(me, t)
    if not role:
        return []
    spot = t.listing.meetup_spot
    if role == "buyer":
        short = spot.replace(" Library lobby", " lobby")
        return [
            {"label": short, "text": f"Can we meet at {spot}?", "icon": "pin"},
            {"label": "Still available?", "text": "Still available?", "icon": ""},
            {"label": "Lowest price?", "text": "Lowest price?", "icon": ""},
        ]
    return [
        {"label": "Insert safe spot", "text": f"Let’s meet at {spot}, it’s a campus safe spot.", "icon": "pin"},
        {"label": "Suggest another time", "text": "Could we do another time? I’m free ", "icon": ""},
    ]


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


def short_spot(listing) -> str:
    """'O’Neill Library lobby' → 'O’Neill lobby' (listing cards and the buyer quick reply)."""
    return listing.meetup_spot.replace(" Library lobby", " lobby")
