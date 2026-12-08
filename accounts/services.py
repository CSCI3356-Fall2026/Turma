"""Connections, privacy, blocking, notifications and sign-in (spec §8.1–8.5, §8.11–8.13).

Views call these functions instead of touching models directly, so every rule lives in one place.
"""

import logging
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, connection, transaction
from django.db.models import Q, QuerySet

from core.clock import now
from core.fmt import and_list, plural
from core.interests import theme_overlap

from .models import Connection, ConnectionRequestLog, EmailLog, Notification, Report, User

DAILY_REQUEST_LIMIT = 20


class ServiceError(Exception):
    """A rule was broken. The message is user-facing copy for an error toast."""


# ---------------------------------------------------------------- blocking

def blocked_ids(me: User) -> set[str]:
    """Everyone hidden from me: people I blocked and people who blocked me."""
    mine = set(me.blocked.values_list("pk", flat=True))
    theirs = set(User.objects.filter(blocked=me).values_list("pk", flat=True))
    return mine | theirs


def student_users() -> QuerySet[User]:
    """Active BC students; Google sign-in owns address verification."""
    return User.objects.filter(is_active=True, is_staff=False, email__iendswith="@bc.edu")


def visible_users(me: User) -> QuerySet[User]:
    return student_users().exclude(pk__in=blocked_ids(me))


def block(me: User, other: User) -> None:
    """Block: removes any connection or request and hides each from the other."""
    from events.models import Event
    from events.services import release_inaccessible_rsvps

    with transaction.atomic():
        me.blocked.add(other)
        Connection.objects.filter(
            Q(from_user=me, to_user=other) | Q(from_user=other, to_user=me)
        ).delete()
        release_inaccessible_rsvps(Event.objects.filter(created_by__in=[me, other]), me, other)


def unblock(me: User, other: User) -> None:
    me.blocked.remove(other)


# ---------------------------------------------------------------- connections

def _pair(me: User, other: User) -> Connection | None:
    return Connection.objects.filter(
        Q(from_user=me, to_user=other) | Q(from_user=other, to_user=me)
    ).first()


def relation(me: User, other: User) -> str:
    """'self' | 'connected' | 'sent' | 'received' | 'none' | 'blocked'."""
    if me.pk == other.pk:
        return "self"
    if other.pk in blocked_ids(me):
        return "blocked"
    c = _pair(me, other)
    if c is None:
        return "none"
    if c.status == Connection.ACCEPTED:
        return "connected"
    return "sent" if c.from_user_id == me.pk else "received"


def connection_with(me: User, other: User) -> Connection | None:
    return _pair(me, other)


def connected_ids(user: User) -> set[str]:
    rows = Connection.objects.filter(
        Q(from_user=user) | Q(to_user=user), status=Connection.ACCEPTED
    ).values_list("from_user_id", "to_user_id")
    return {b if a == user.pk else a for a, b in rows}


def are_connected(a: User, b: User) -> bool:
    return Connection.objects.filter(
        Q(from_user=a, to_user=b) | Q(from_user=b, to_user=a), status=Connection.ACCEPTED
    ).exists()


def friends(me: User) -> QuerySet[User]:
    """Accepted connections, minus blocks."""
    return student_users().filter(pk__in=connected_ids(me) - blocked_ids(me))


def request_connection(me: User, other: User, note: str = "", *, listing_id: str | None = None) -> Connection:
    # SQLite has no row locks: a deferred transaction that reads before its first
    # write cannot safely upgrade under contention. Validate outside the write
    # transaction there; unordered uniqueness resolves simultaneous pair creation.
    if not connection.features.has_select_for_update:
        return _request_connection(me, other, note, listing_id)
    # Lock in a consistent order on databases with row locks; the unordered unique
    # constraint also protects SQLite and callers outside this service.
    with transaction.atomic():
        list(User.objects.select_for_update().filter(pk__in=[me.pk, other.pk]).order_by("pk"))
        return _request_connection(me, other, note, listing_id)


def _request_connection(me: User, other: User, note: str, listing_id: str | None) -> Connection:
    if student_users().filter(pk__in=[me.pk, other.pk]).count() != 2:
        raise ServiceError("You can’t connect with this person.")
    rel = relation(me, other)
    if rel in ("self", "blocked"):
        raise ServiceError("You can’t connect with this person.")
    if rel == "connected":
        raise ServiceError(f"You’re already connected with {other.name}.")
    if rel == "received":  # they already asked: accept instead
        c = _pair(me, other)
        assert c is not None
        accept_connection(me, c)
        return c
    if rel == "sent":
        c = _pair(me, other)
        assert c is not None
        return c
    since = now() - timedelta(days=1)
    if ConnectionRequestLog.objects.filter(user=me, created_at__gte=since).count() >= DAILY_REQUEST_LIMIT:
        raise ServiceError("You’ve sent a lot of requests today. Try again tomorrow.")
    demo_request = settings.DEBUG and other.is_demo
    with transaction.atomic():
        try:
            with transaction.atomic():
                c = Connection.objects.create(from_user=me, to_user=other, note=note.strip()[:300])
        except IntegrityError:
            # A concurrent request won the pair. Re-evaluate its direction/status.
            if _pair(me, other) is None:
                raise
            return _request_connection(me, other, note, listing_id)
        ConnectionRequestLog.objects.create(user=me, listing_id=listing_id)
        if not demo_request:
            notify(
                other, "connection_request", f"{me.name} sent you a connection request",
                href="/connections", actor=me,
            )
    if demo_request:
        accept_connection(other, c)
    return c


def accept_connection(me: User, c: Connection) -> None:
    if student_users().filter(pk__in=[me.pk, c.from_user_id]).count() != 2:
        raise ServiceError("That request isn’t available anymore.")
    hidden = blocked_ids(me)
    with transaction.atomic():
        accepted_at = now()
        updated = Connection.objects.filter(
            pk=c.pk, to_user=me, status=Connection.PENDING,
        ).exclude(from_user_id__in=hidden).update(
            status=Connection.ACCEPTED, accepted_at=accepted_at,
        )
        if not updated:
            raise ServiceError("That request isn’t available anymore.")
        c.status, c.accepted_at = Connection.ACCEPTED, accepted_at
        notify(
            c.from_user, "connection_accepted", f"{me.name} accepted your connection request",
            href=f"/u/{me.pk}", actor=me,
        )


def decline_connection(me: User, c: Connection) -> None:
    """Silent: the requester isn't told, and it disappears from their Sent list too."""
    deleted, _ = Connection.objects.filter(pk=c.pk, to_user=me, status=Connection.PENDING).delete()
    if not deleted:
        raise ServiceError("That request isn’t available anymore.")


def cancel_connection(me: User, c: Connection) -> None:
    deleted, _ = Connection.objects.filter(pk=c.pk, from_user=me, status=Connection.PENDING).delete()
    if not deleted:
        raise ServiceError("That request isn’t available anymore.")


def remove_connection(me: User, other: User) -> None:
    """Ends the connection. Existing DMs become read-only (enforced in messaging.services)."""
    from events.models import CONNECTIONS, Event
    from events.services import release_inaccessible_rsvps

    with transaction.atomic():
        removed, _ = Connection.objects.filter(
            Q(from_user=me, to_user=other) | Q(from_user=other, to_user=me), status=Connection.ACCEPTED
        ).delete()
        if removed:
            events = Event.objects.filter(created_by__in=[me, other], visibility=CONNECTIONS)
            release_inaccessible_rsvps(events, me, other)


def received_requests(me: User) -> QuerySet[Connection]:
    return (
        Connection.objects.filter(to_user=me, status=Connection.PENDING)
        .exclude(from_user__in=blocked_ids(me))
        .select_related("from_user")
    )


def sent_requests(me: User) -> QuerySet[Connection]:
    return (
        Connection.objects.filter(from_user=me, status=Connection.PENDING)
        .exclude(to_user__in=blocked_ids(me))
        .select_related("to_user")
    )


def accepted_connections(me: User) -> list[Connection]:
    hidden = blocked_ids(me)
    rows = (
        Connection.objects.filter(Q(from_user=me) | Q(to_user=me), status=Connection.ACCEPTED)
        .select_related("from_user", "to_user")
        .order_by("-accepted_at")
    )
    return [c for c in rows if c.other(me).pk not in hidden]


def requests_banner_text(me: User) -> str:
    """'Dana L. and Theo B. want to connect' / 'A wants to connect' / 'A, B and 3 others want to connect'."""
    names = [c.from_user.name for c in received_requests(me).order_by("-created_at")]
    if not names:
        return ""
    if len(names) == 1:
        return f"{names[0]} wants to connect"
    if len(names) == 2:
        return f"{and_list(names)} want to connect"
    return f"{names[0]}, {names[1]} and {len(names) - 2} others want to connect"


# ---------------------------------------------------------------- reasons & suggestions




def mutual_friend_count(me: User, other: User) -> int:
    return len(connected_ids(me) & connected_ids(other))


def reason_line(me: User, other: User) -> str:
    """Explain a student suggestion using visible profile data and mutual connections."""
    mutual = mutual_friend_count(me, other)
    if mutual:
        major = f"{other.major} · " if other.major and can_see_major(me, other) else ""
        return f"{major}{plural(mutual, 'mutual friend')}"
    common = [i for i in other.interests if i in me.interests]
    if common and can_see_bio(me, other):
        return ", ".join(common[:2])
    return other.major if other.major and can_see_major(me, other) else "BC student"



def connected_reason(me: User, other: User) -> str:
    return reason_line(me, other)



@dataclass
class PersonSuggestion:
    user: User
    reason: str
    score: int


def suggest_people(me: User, by: str = "all", limit: int = 3) -> list[PersonSuggestion]:
    """People you may know: not connected, no pending request, not blocked.
    by = 'year' | 'interest' | 'all' (onboarding step 4 re-ranks/filters)."""
    exclude = connected_ids(me) | blocked_ids(me) | {me.pk}
    pending = Connection.objects.filter(Q(from_user=me) | Q(to_user=me), status=Connection.PENDING)
    exclude |= {c.other(me).pk for c in pending.select_related("from_user", "to_user")}
    out: list[PersonSuggestion] = []
    candidates = student_users().exclude(pk__in=exclude).filter(onboarding_complete=True)
    demo = candidates.filter(is_demo=True).first() if settings.DEBUG else None
    if demo:
        out.append(PersonSuggestion(demo, "Demo student · requests accept automatically", 10**6))
        candidates = candidates.exclude(pk=demo.pk)
    for u in candidates:
        visible_interests = u.interests if can_see_bio(me, u) else []
        shared_interests = len(set(me.interests) & set(visible_interests))
        same_major = bool(u.major) and can_see_major(me, u) and u.major == me.major
        same_year = bool(me.class_year) and me.class_year == u.class_year
        mutual = mutual_friend_count(me, u)
        if by == "year" and not same_year:
            continue
        if by == "interest" and not shared_interests:
            continue
        score = (mutual * 3 + shared_interests * 2 + theme_overlap(me.interests, visible_interests)
                 + (2 if same_year else 0) + (1 if same_major else 0))
        if by == "all" and score == 0:
            continue
        out.append(PersonSuggestion(u, onboarding_reason(me, u, by), score))
    out.sort(key=lambda s: (-s.score, s.user.name))
    return out[:limit]


def onboarding_reason(me: User, other: User, by: str) -> str:
    return reason_line(me, other)



# ---------------------------------------------------------------- privacy

def _visible(level: str, me: User, other: User) -> bool:
    if me.pk == other.pk or level in ("everyone", "bc"):
        return True  # every signed-in user is a BC student
    return level == "connections" and are_connected(me, other)


def can_see_bio(me: User, other: User) -> bool:
    return _visible(other.privacy_bio_interests, me, other)


def can_see_major(me: User, other: User) -> bool:
    return _visible(other.privacy_major_minor, me, other)





# ---------------------------------------------------------------- notifications

#
# Spec §8. Each notification type has a per-student delivery channel (In-app, Email or Both) stored
# on the User. To add a type (e.g. RSVPs when events return): add a CharField to User, a migration,
# an entry in NOTIFICATION_TYPES and its kinds in TYPE_FOR_KIND. The settings page picks it up.
#
# Privacy: notification text names people only by User.name, which is always "First L.", and never
# includes connection notes, message text or anything a student limited to connections.

@dataclass(frozen=True)
class NotificationType:
    field: str          # User field holding the channel
    title: str          # settings label
    desc: str
    icon: str
    color: str
    meta: str           # label shown before the time in the bell list
    immediate_email: bool  # False = emailed later by a scheduled command (messages)


NOTIFICATION_TYPES = {
    "connection_requests": NotificationType(
        "notify_connection_requests", "Connection requests", "New requests to you, and when yours is accepted",
        "users", "c2", "Connections", immediate_email=True,
    ),
    "messages": NotificationType(
        "notify_messages", "Messages", "New direct and group messages. Emails wait 10 minutes and skip what you’ve read",
        "chat", "c5", "Message", immediate_email=False,
    ),
    "clubs": NotificationType(
        "notify_clubs", "Clubs", "Announcements from your clubs, requests to join clubs you run, and answers to yours",
        "users", "c3", "Clubs", immediate_email=True,
    ),
    "events": NotificationType(
        "notify_events", "Events", "Someone RSVPs to an event you created, or a waitlist spot opens up for you",
        "cal", "c2", "Events", immediate_email=True,
    ),
}
TYPE_FOR_KIND = {
    "connection_request": "connection_requests",
    "connection_accepted": "connection_requests",
    "message": "messages",
    "club_announcement": "clubs",
    "club_request": "clubs",
    "club_approved": "clubs",
    "event_promoted": "events",
    "event_rsvp": "events",
}
CHANNELS = {"in_app": "In-app", "email": "Email", "both": "Both"}
CHANNEL_FIELDS = [t.field for t in NOTIFICATION_TYPES.values()]


def wants_in_app(user: User, type_key: str) -> bool:
    return getattr(user, NOTIFICATION_TYPES[type_key].field) in ("in_app", "both")


def wants_email(user: User, type_key: str) -> bool:
    return getattr(user, NOTIFICATION_TYPES[type_key].field) in ("email", "both")


# ---- email delivery
#
# Every notification email is saved as an EmailLog row first and sent once the surrounding
# database transaction commits. A send that fails stays in the table as "failed" and is retried by
# the scheduled `send_notification_emails` command, so an Email-only student never silently loses
# a notification. Each send first claims its row with a conditional UPDATE, so two overlapping
# runs can never send the same email twice.

EMAIL_MAX_ATTEMPTS = 5
EMAIL_CLAIM_TIMEOUT = timedelta(minutes=10)  # a "sending" row older than this was abandoned
email_log = logging.getLogger("turma.notifications")


def queue_notification_email(user: User, subject: str, body: str) -> EmailLog | None:
    """Save an email to a student's verified BC address and send it after the current transaction
    commits. Returns None (nothing queued) for non-BC addresses."""
    if not user.email.lower().endswith("@bc.edu"):
        return None
    footer = f"\n\nChange which notifications you get by email: {settings.SITE_URL}/settings"
    row = EmailLog.objects.create(to=user.email, subject=subject, body=body + footer)
    transaction.on_commit(lambda: deliver_email(row.pk))
    return row


def _claim_email(pk: int) -> bool:
    """Atomically take a row that is due for sending. Only one caller can win."""
    t = now()
    due = Q(status__in=[EmailLog.PENDING, EmailLog.FAILED]) | Q(status=EmailLog.SENDING, claimed_at__lt=t - EMAIL_CLAIM_TIMEOUT)
    return EmailLog.objects.filter(due, pk=pk, attempts__lt=EMAIL_MAX_ATTEMPTS).update(
        status=EmailLog.SENDING, claimed_at=t,
    ) == 1


def deliver_email(pk: int) -> bool:
    """Send one queued email if no one else is sending it. Returns True if it was sent now."""
    if not _claim_email(pk):
        return False
    row = EmailLog.objects.get(pk=pk)
    attempts = row.attempts + 1
    try:
        if not send_mail(row.subject, row.body, settings.DEFAULT_FROM_EMAIL, [row.to], fail_silently=False):
            raise RuntimeError("the mail backend accepted no messages")
    except Exception as e:  # noqa: BLE001: any backend error must be recorded, not raised into the request
        error = f"{type(e).__name__}: {e}"[:300]
        EmailLog.objects.filter(pk=pk).update(status=EmailLog.FAILED, attempts=attempts, last_error=error)
        final = " Giving up." if attempts >= EMAIL_MAX_ATTEMPTS else " Will retry."
        email_log.error("Notification email %s to %s failed (attempt %d of %d): %s.%s",
                        pk, row.to, attempts, EMAIL_MAX_ATTEMPTS, error, final)
        return False
    EmailLog.objects.filter(pk=pk).update(status=EmailLog.SENT, attempts=attempts, sent_at=now(), last_error="")
    return True


def retry_pending_emails() -> tuple[int, int]:
    """Send every email that is pending, failed (with attempts left) or abandoned mid-send.
    Returns (sent, still_failing)."""
    stale = now() - EMAIL_CLAIM_TIMEOUT
    due = EmailLog.objects.filter(
        Q(status__in=[EmailLog.PENDING, EmailLog.FAILED]) | Q(status=EmailLog.SENDING, claimed_at__lt=stale),
        attempts__lt=EMAIL_MAX_ATTEMPTS,
    ).order_by("created_at").values_list("pk", flat=True)
    sent = failed = 0
    for pk in list(due):
        if deliver_email(pk):
            sent += 1
        elif EmailLog.objects.filter(pk=pk, status=EmailLog.FAILED).exists():
            failed += 1
    return sent, failed


def notify(
    user: User, kind: str, text: str, *, href: str, actor: User | None = None, thread=None,
) -> Notification | None:
    """Deliver one notification using the student's channel for its type (spec §8).

    In-app (or Both) creates the bell row. Email (or Both) sends an email straight away for
    types with immediate_email; messages are emailed later by `send_message_emails`.
    Nothing is delivered for your own actions or from someone either of you blocked.
    Returns the in-app notification, or None if there isn't one.
    """
    if actor is not None and actor.pk == user.pk:
        return None
    if actor is not None and actor.pk in blocked_ids(user):
        return None
    type_key = TYPE_FOR_KIND[kind]
    ntype = NOTIFICATION_TYPES[type_key]
    n = None
    if wants_in_app(user, type_key):
        n = Notification.objects.create(
            user=user, kind=kind, text=text, meta=ntype.meta, href=href, actor=actor, thread=thread,
        )
    if ntype.immediate_email and wants_email(user, type_key):
        queue_notification_email(user, f"{text} on Turma", f"{text}.\n\nOpen Turma: {settings.SITE_URL}{href}")
    return n


def _visible_notifications(me: User) -> QuerySet[Notification]:
    """Only my own notifications, minus anything from people either of us blocked."""
    return me.notifications.exclude(actor_id__in=blocked_ids(me))


def unread_notification_count(me: User) -> int:
    return _visible_notifications(me).filter(read=False).count()


def recent_notifications(me: User, limit: int = 20) -> list[Notification]:
    """Newest first."""
    return list(_visible_notifications(me).select_related("actor").order_by("-created_at", "-pk")[:limit])


def mark_all_read(me: User) -> None:
    me.notifications.filter(read=False).update(read=True, seen=True)


def mark_read(me: User, notification_id: int) -> Notification | None:
    """Open one of MY notifications. Someone else's ID finds nothing, so it can't be read or marked."""
    n = me.notifications.filter(pk=notification_id).first()
    if n and not n.read:
        n.read = True
        n.seen = True
        n.save(update_fields=["read", "seen"])
    return n


# ---------------------------------------------------------------- safety

def report(me: User, target_type: str, target_id: str, reason: str, details: str = "") -> Report:
    if not reason:
        raise ServiceError("Pick a reason for the report.")
    return Report.objects.create(
        reporter=me, target_type=target_type, target_id=target_id, reason=reason, details=details.strip()[:2000],
    )


# ---------------------------------------------------------------- sign-in

@dataclass
class SignInResult:
    user: User | None = None
    is_new: bool = False
    blocked_email: str = ""


def split_full_name(full_name: str) -> tuple[str, str]:
    """'Riley Q. Nguyen' -> ('Riley', 'Q. Nguyen'). Used when Google sends only a single `name`."""
    parts = full_name.split()
    return (parts[0], " ".join(parts[1:])) if parts else ("", "")


def name_fields(first_name: str, last_name: str) -> dict:
    """The stored display name ('Jordan D.') and avatar initials derived from first + last name."""
    first, last = first_name.strip(), last_name.strip()
    display = f"{first} {last[0].upper()}." if first and last else first or last
    initials = (first[:1] + last[:1]).upper()
    return {"first_name": first, "last_name": last, "name": display, "initials": initials}


def sign_in_with_google_profile(
    email: str, email_verified: bool, hd: str, name: str, picture: str = "",
    given_name: str = "", family_name: str = "",
) -> SignInResult:
    """Only verified @bc.edu Google accounts get in. Anything else is blocked and nothing is stored.

    This is the single entry point the real Google sign-in (accounts.google) should call after it
    has verified the ID token. The dev picker calls it with the same arguments.
    """
    email = email.strip().lower()
    if not (email.endswith("@bc.edu") and email_verified and hd == "bc.edu"):
        return SignInResult(blocked_email=email)
    user = User.objects.filter(email__iexact=email).first()
    # Google's own given/family names win; fall back to splitting the single `name` claim.
    first, last = (given_name.strip(), family_name.strip()) if given_name.strip() else split_full_name(name)
    if user:
        changed = []
        if picture and picture != user.google_photo_url:  # keep the Google photo current
            user.google_photo_url = picture
            changed.append("google_photo_url")
        if first and last:  # the name is never user-editable: it always mirrors the BC Google account
            fields = name_fields(first, last)
            changed += [k for k, v in fields.items() if getattr(user, k) != v]
            for k, v in fields.items():
                setattr(user, k, v)
        if changed:
            user.save(update_fields=sorted(set(changed)))
        return SignInResult(user=user, is_new=False)
    fields = name_fields(first, last)
    if not fields["name"]:  # Google sent no name at all
        fields.update(name=email.split("@")[0], initials=email[:2].upper())
    user = User.objects.create(
        username=email, email=email, color="c2", google_photo_url=picture,
        onboarding_complete=False, gradient="g2", **fields,
    )
    return SignInResult(user=user, is_new=True)


# ---------------------------------------------------------------- onboarding, profile & settings helpers

PRIVACY_SHORT = {"everyone": "Everyone", "connections": "Connections"}
PRIVACY_LONG = {"everyone": "Everyone", "connections": "Connections only"}


def onboarding_people(me: User, by: str = "year", limit: int = 3) -> list[tuple[PersonSuggestion, str]]:
    """Onboarding step 4: like suggest_people(), but people I've just sent a request to stay in the
    list (shown as "Pending") so the list doesn't reshuffle after each tap. Returns (suggestion, rel)."""
    exclude = connected_ids(me) | blocked_ids(me) | {me.pk}
    received = Connection.objects.filter(to_user=me, status=Connection.PENDING).values_list("from_user_id", flat=True)
    exclude |= set(received)
    sent = set(Connection.objects.filter(from_user=me, status=Connection.PENDING).values_list("to_user_id", flat=True))
    rows: list[PersonSuggestion] = []
    for u in student_users().exclude(pk__in=exclude).filter(onboarding_complete=True):
        visible_interests = u.interests if can_see_bio(me, u) else []
        shared_interests = len(set(me.interests) & set(visible_interests))
        same_major = bool(u.major) and can_see_major(me, u) and u.major == me.major
        same_year = bool(me.class_year) and me.class_year == u.class_year
        if by == "year" and not same_year:
            continue
        if by == "interest" and not shared_interests:
            continue
        mutual = mutual_friend_count(me, u)
        score = (mutual * 3 + shared_interests * 2 + theme_overlap(me.interests, visible_interests)
                 + (2 if same_year else 0) + (1 if same_major else 0))
        rows.append(PersonSuggestion(u, onboarding_reason(me, u, by), score))
    rows.sort(key=lambda s: (-s.score, s.user.name))
    return [(s, "sent" if s.user.pk in sent else "none") for s in rows[:limit]]





def major_line(user: User, *, year: bool = True) -> str:
    """'Computer Science major · Economics minor · Class of 2029' (missing parts omitted; never abbreviated)."""
    parts = []
    if user.major and user.second_major:
        parts.append(f"{user.major} and {user.second_major} majors")
    elif user.major:
        parts.append(f"{user.major} major")
    if user.minor:
        parts.append(f"{user.minor} minor")
    if year and user.class_year:
        parts.append("Grad student" if user.class_year == "Grad" else f"Class of {user.class_year}")
    return " · ".join(parts)


def save_preferences(me: User, data) -> None:
    """Notification channels (in_app / email / both) and privacy levels. Only valid keys present in
    `data` change, and they apply from the next notification on."""
    fields = []
    for key in CHANNEL_FIELDS:
        if data.get(key) in CHANNELS:
            setattr(me, key, data.get(key))
            fields.append(key)
    for key in ("privacy_bio_interests", "privacy_major_minor"):
        if data.get(key) in PRIVACY_LONG:
            setattr(me, key, data.get(key))
            fields.append(key)
    if data.get("privacy_clubs") in ("connections", "private"):
        me.privacy_clubs = data.get("privacy_clubs")
        fields.append("privacy_clubs")
    if fields:
        me.save(update_fields=fields)


def blocked_people(me: User) -> QuerySet[User]:
    return me.blocked.all().order_by("name")


def delete_user_account(user: User) -> None:
    """Permanently delete an account and completely wipe associated data.

    - Deletes any group chats created by the user (Option A).
    - Deletes 1-on-1 DMs involving the user.
    - Removes user from any other group chats; dissolves chats that drop below 2 participants.
    - Removes all connections and connection requests.
    - Cleans up uploaded photo.
    - Cascades deletion of the User record (posts, comments, notifications).
    """
    from clubs.models import Membership
    from clubs.services import hand_off_clubs
    from events.models import Event
    from events.services import release_user
    from messaging.models import Thread

    with transaction.atomic():
        # 0. Give up event seats so waitlisted students move up.
        release_user(user)

        # 1. Group chats created by the user
        Thread.objects.filter(kind="group", created_by=user).delete()
        for t in Thread.objects.filter(kind="group", created_by__isnull=True, participants=user):
            first_msg = t.messages.order_by("created_at").first()
            if first_msg and first_msg.sender_id == user.pk:
                t.delete()

        # 2. DMs involving the user
        Thread.objects.filter(kind="dm", participants=user).delete()

        # 3. For any remaining group chats where user was merely a participant:
        for t in Thread.objects.filter(kind="group", participants=user):
            t.participants.remove(user)
            if t.participants.count() < 2:
                t.delete()

        # 4. Pass clubs and their events to the current president after any handoff.
        hand_off_clubs(user)
        hosted = Event.objects.filter(created_by=user, host_club_id__isnull=False)
        presidents = Membership.objects.filter(
            role=Membership.PRESIDENT,
            club_id__in=hosted.order_by().values("host_club_id"),
        )
        for club_id, president_id in presidents.values_list("club_id", "user_id"):
            hosted.filter(host_club_id=club_id).update(created_by_id=president_id)

        # 5. Connections
        Connection.objects.filter(Q(from_user=user) | Q(to_user=user)).delete()
        ConnectionRequestLog.objects.filter(user=user).delete()

        # 6. User photo
        if user.photo:
            try:
                user.photo.delete(save=False)
            except Exception:
                pass

        # 7. Delete user (Django cascade handles all related rows)
        user.delete()

