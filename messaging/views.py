"""Messages and Connections pages (spec §11.8).

    /messages                  inbox (mobile) · two-pane messenger with the most recent thread (desktop)
    /messages/new              POST: New chat (DM or group, connections only) → the thread
    /messages/<id>             thread (mobile) · two-pane with that thread selected (desktop)
    /messages/<id>/send        POST: send a message (fetch → JSON with the bubble HTML)
    /messages/<id>/poll        GET: live updates for an open chat (new messages, Seen, can-send, unread)
    /messages/unread           GET: number of chats with unread messages (live badge)
    /messages/<id>/read        POST: mark read (desktop auto-selected thread)
    /messages/<id>/mute        POST: mute / unmute a group chat
    /messages/<id>/leave       POST: leave a group chat
    /connections               requests / sent / connected (+ people search `?q=`)
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from django.db.models import Q
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.template.loader import render_to_string
from django.urls import path
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts import services as acc
from accounts.models import User
from accounts.services import ServiceError
from core import fmt
from core.http import done, is_ajax

from . import services as svc
from .models import Message, Thread

FILTERS = ("all", "dm", "group")
CONN_TABS = {"requests": "req", "sent": "sent", "connected": "conn"}





def _thread_or_404(me: User, thread_id: str) -> Thread:
    t = get_object_or_404(Thread.objects, pk=thread_id)
    if not svc.is_participant(me, t):
        raise Http404
    other = svc.other_user(me, t)
    if other is not None and other.pk in acc.blocked_ids(me):
        raise Http404
    return t


# ---------------------------------------------------------------- context builders

def _list_ctx(me: User) -> dict[str, Any]:
    """Thread rows, filter counts, requests banner and New chat contacts (both layouts)."""
    rows = svc.rows_for(me)
    pending = acc.received_requests(me).count()
    return {
        "rows": rows,
        "counts": {k: sum(1 for r in rows if r.filter_kind == k) for k in ("dm", "group")},
        "pending": pending,
        "banner": acc.requests_banner_text(me) if pending else "",
        "contacts": svc.recent_contacts(me),
    }


@dataclass
class Item:
    """One entry in a thread body: day separator, sender name, listing card, bubble or system card."""

    kind: str  # day | name | listing | msg | system
    text: str = ""
    m: Message | None = None
    mine: bool = False
    extra: dict = field(default_factory=dict)


def _items(me: User, t: Thread, msgs: list[Message], prev: Message | None = None) -> list[Item]:
    """Thread entries. `prev` is the message shown just before `msgs` (live updates), so a day
    separator or sender name is only added when the day or sender actually changes."""
    items: list[Item] = []
    prev_day = fmt.et(prev.created_at).date() if prev else None
    prev_sender = prev.sender_id if prev and not prev.system else None
    names = t.kind == "group"
    for m in msgs:
        day = fmt.et(m.created_at).date()
        if day != prev_day:
            items.append(Item("day", fmt.day_separator(m.created_at), m))
            prev_day, prev_sender = day, None
        if m.system:
            items.append(Item("system", m.text, m))
            prev_sender = None
            continue
        mine = m.sender_id == me.pk
        if m.listing is not None:  # "Message seller": what the message is about
            items.append(Item("listing", m.listing.title, m, mine, {"listing": m.listing}))
            prev_sender = None
        if names and not mine and m.sender_id != prev_sender:
            items.append(Item("name", fmt.first_name(m.sender.name), m))
        items.append(Item("msg", m.text, m, mine))
        prev_sender = m.sender_id
    return items


def _thread_ctx(me: User, t: Thread, prefill: bool = False) -> dict[str, Any]:
    row = svc.thread_row(me, t)
    other = svc.other_user(me, t)
    can, why = svc.can_send(me, t)
    msgs = list(t.messages.select_related("sender", "listing").order_by("created_at")) if svc.can_read_history(me, t) else []
    connected = bool(other) and acc.are_connected(me, other)
    if other is not None:
        hint = svc.reply_hint(other)
        subline = (f"Connected · usually replies in {hint}" if hint else "Connected") if connected else ""
        since = svc.connected_since(me, other)
        d_subline = f"Connected since {fmt.month_day(since)}" if since else ""
    else:
        subline = d_subline = fmt.plural(svc.member_count(t), "member")
    return {
        "t": t,
        "row": row,
        "other": other,
        "can_send": can,
        "cant_reason": why,
        "reconnect_rel": acc.relation(me, other) if other and not can else "",
        "items": _items(me, t, msgs),
        "subline": subline,
        "d_subline": d_subline,
        "muted": svc.is_muted(me, t),
        "is_group": t.kind == "group",
        "last_id": msgs[-1].pk if msgs else 0,
        "seen": svc.seen_by_other(me, t),
        "receipt": svc.receipt(me, t),
    }


# ---------------------------------------------------------------- messages

@require_GET
def inbox(request: HttpRequest) -> HttpResponse:
    me = request.user
    f = request.GET.get("filter", "all")
    ctx: dict[str, Any] = {"filter": f if f in FILTERS else "all", "open_new": request.GET.get("new") == "1"}
    if getattr(request, "fail_mode", False):
        ctx["failed"] = True
        ctx["pending"] = acc.received_requests(me).count()
        return render(request, "messaging/inbox.html", ctx)
    ctx.update(_list_ctx(me))
    first = next((r for r in ctx["rows"] if r.thread), None)  # club chats open on their own page
    if first:
        ctx.update(_thread_ctx(me, first.thread))
        ctx["selected_id"] = first.thread.pk
        ctx["auto_read"] = first.unread > 0  # desktop shows it, so the page marks it read there
    return render(request, "messaging/inbox.html", ctx)


@require_GET
def thread(request: HttpRequest, thread_id: str) -> HttpResponse:
    me = request.user
    t = _thread_or_404(me, thread_id)
    if getattr(request, "fail_mode", False):
        ctx = {"failed": True, "t": t, "row": svc.thread_row(me, t), "other": svc.other_user(me, t),
               "pending": acc.received_requests(me).count(), "selected_id": t.pk}
        return render(request, "messaging/thread.html", ctx)
    svc.mark_read(me, t)
    ctx = _list_ctx(me)
    ctx.update(_thread_ctx(me, t, prefill=request.GET.get("prefill") == "1"))
    ctx["selected_id"] = t.pk
    return render(request, "messaging/thread.html", ctx)


@require_http_methods(["GET", "POST"])
def new_chat(request: HttpRequest) -> HttpResponse:
    if request.method == "GET":
        return HttpResponseRedirect("/messages?new=1")
    kind = request.POST.get("kind", "dm")
    try:
        t = svc.start_chat(
            request.user, kind if kind in ("dm", "group") else "dm", request.POST.getlist("users"),
            request.POST.get("name", "") if kind == "group" else "",
        )
    except ServiceError as e:
        return done(request, error=str(e))
    return done(request, redirect=f"/messages/{t.pk}")


@require_POST
def send(request: HttpRequest, thread_id: str) -> HttpResponse:
    me = request.user
    t = _thread_or_404(me, thread_id)
    prev = t.messages.order_by("-created_at").first()
    try:
        m = svc.send(me, t, request.POST.get("text", ""))
    except ServiceError as e:
        return done(request, error=str(e))
    new_day = prev is None or fmt.et(prev.created_at).date() != fmt.et(m.created_at).date()
    html = render_to_string(
        "messaging/_sent.html", {"m": m, "day": fmt.day_separator(m.created_at) if new_day else ""}, request=request,
    )
    toast = None
    if prev is None and request.POST.get("prefill") == "1":
        other = svc.other_user(me, t)
        phrase = svc.reply_phrase(other) if other else ""
        toast = f"Sent. {other.first} usually replies in {phrase}" if other and phrase else "Sent"
    return done(
        request, toast=toast, redirect=None if is_ajax(request) else f"/messages/{t.pk}",
        append={"#m-bubbles": html, "#d-bubbles": html}, html=html, receipt=svc.receipt(me, t),
    )


@require_GET
def poll(request: HttpRequest, thread_id: str) -> HttpResponse:
    """Live updates for an open chat (the page calls this every few seconds).

    Returns the messages after `after` as ready-made HTML, whether the student can still send (a
    removed connection turns the chat read-only), the "Seen" state and the unread-chat count. Same
    access rules as opening the chat: non-participants and blocked students get a 404, and a chat
    that was never established between connections returns nothing. `visible=1` means the chat is
    on screen, so new messages from others are marked read."""
    me = request.user
    t = _thread_or_404(me, thread_id)
    try:
        after = max(int(request.GET.get("after", "0")), 0)
    except ValueError:
        after = 0
    can, _ = svc.can_send(me, t)
    body: dict[str, Any] = {"ok": True, "html": "", "last": after, "can_send": can}
    if svc.can_read_history(me, t):
        new = list(t.messages.filter(pk__gt=after).select_related("sender", "listing").order_by("pk"))
        if new:
            prev = t.messages.filter(pk__lte=after).order_by("-pk").first()
            body["html"] = render_to_string("messaging/_items.html", {"items": _items(me, t, new, prev)}, request=request)
            body["last"] = new[-1].pk
            if request.GET.get("visible") == "1" and any(m.sender_id != me.pk for m in new):
                svc.mark_read(me, t)
    body["seen"] = svc.seen_by_other(me, t)
    body["receipt"] = svc.receipt(me, t)
    body["unread_threads"] = svc.unread_thread_count(me)
    return JsonResponse(body)


@require_GET
def unread(request: HttpRequest) -> HttpResponse:
    """Number of chats with unread messages, for the live Messages badge."""
    return JsonResponse({"ok": True, "threads": svc.unread_thread_count(request.user)})


@require_POST
def read(request: HttpRequest, thread_id: str) -> HttpResponse:
    svc.mark_read(request.user, _thread_or_404(request.user, thread_id))
    return done(request)


@require_POST
def mute(request: HttpRequest, thread_id: str) -> HttpResponse:
    me = request.user
    t = _thread_or_404(me, thread_id)
    if t.kind != "group":
        return done(request, error="Only group chats can be muted.")
    on = request.POST.get("muted", "1") == "1"
    svc.set_muted(me, t, on)
    return done(request, toast="Chat muted" if on else "Chat unmuted", redirect=f"/messages/{t.pk}")


@require_POST
def leave(request: HttpRequest, thread_id: str) -> HttpResponse:
    me = request.user
    t = _thread_or_404(me, thread_id)
    name = t.name or "the group"
    try:
        svc.leave_group(me, t)
    except ServiceError as e:
        return done(request, error=str(e))
    return done(request, toast=f"You left {name}", redirect="/messages")


# ---------------------------------------------------------------- connections

@dataclass
class Person:
    user: User
    line: str
    when: datetime | None = None
    note: str = ""


def _search(me: User, q: str) -> list[dict[str, Any]]:
    people = (
        acc.visible_users(me)
        .filter(onboarding_complete=True, last_login__isnull=False, is_demo=False)
        .filter(Q(name__icontains=q) | Q(email__icontains=q))
        .order_by("name")[:20]
    )
    return [{"u": u, "rel": acc.relation(me, u), "reason": acc.reason_line(me, u)} for u in people]


@require_GET
def connections(request: HttpRequest) -> HttpResponse:
    me = request.user
    q = request.GET.get("q", "").strip()
    failed = getattr(request, "fail_mode", False)
    if is_ajax(request):
        html = render_to_string(
            "messaging/_results.html", {"results": [] if failed else _search(me, q), "q": q, "failed": failed},
            request=request,
        )
        return JsonResponse({"ok": True, "html": html})
    ctx: dict[str, Any] = {"q": q, "tab": CONN_TABS.get(request.GET.get("tab", ""), "req"), "failed": failed}
    if failed:
        ctx["pending"] = acc.received_requests(me).count()
        return render(request, "messaging/connections.html", ctx)
    received = [Person(c.from_user, acc.reason_line(me, c.from_user), note=c.note)
                for c in acc.received_requests(me)]
    sent = [Person(c.to_user, "", c.created_at) for c in acc.sent_requests(me)]
    connected = [Person(o, acc.connected_reason(me, o)) for o in (c.other(me) for c in acc.accepted_connections(me))]
    ctx.update(
        received=received,
        sent=sent,
        connected=connected,
        suggestions=[Person(s.user, acc.reason_line(me, s.user)) for s in acc.suggest_people(me)],
        pending=len(received),
        results=_search(me, q) if q else [],
    )
    return render(request, "messaging/connections.html", ctx)


urlpatterns = [
    path("messages", inbox, name="messages"),
    path("messages/new", new_chat, name="new_chat"),
    path("messages/unread", unread, name="unread_threads"),
    path("messages/<str:thread_id>", thread, name="thread"),
    path("messages/<str:thread_id>/send", send, name="send_message"),
    path("messages/<str:thread_id>/poll", poll, name="poll_thread"),
    path("messages/<str:thread_id>/read", read, name="read_thread"),
    path("messages/<str:thread_id>/mute", mute, name="mute_thread"),
    path("messages/<str:thread_id>/leave", leave, name="leave_thread"),
    path("connections", connections, name="connections"),
]
