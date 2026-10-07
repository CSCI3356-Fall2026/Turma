"""Messages and Connections pages (spec §11.8).

    /messages                  inbox (mobile) · two-pane messenger with the most recent thread (desktop)
    /messages/new              POST: New chat (DM or group, connections only) → the thread
    /messages/<id>             thread (mobile) · two-pane with that thread selected (desktop)
    /messages/<id>/send        POST: send a message (fetch → JSON with the bubble HTML)
    /messages/<id>/read        POST: mark read (desktop auto-selected thread)
    /messages/<id>/mute        POST: mute / unmute a club or group chat
    /connections               requests / sent / connected (+ people search `?q=`)
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.template import TemplateDoesNotExist
from django.template.loader import get_template, render_to_string
from django.urls import path
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts import services as acc
from accounts.models import User
from accounts.services import ServiceError
from core import fmt
from core.http import done, is_ajax

from . import services as svc
from .models import Message, Thread

FILTERS = ("all", "market", "club")
CONN_TABS = {"requests": "req", "sent": "sent", "connected": "conn"}
MARK_SOLD = "components/mark_sold.html"  # built by the Market pages (seller-only "Mark as sold")


def _has_template(name: str) -> bool:
    try:
        get_template(name)
    except TemplateDoesNotExist:
        return False
    return True


def _thread_or_404(me: User, thread_id: str) -> Thread:
    t = get_object_or_404(Thread.objects.select_related("club", "listing", "listing__seller"), pk=thread_id)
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
        "counts": {k: sum(1 for r in rows if r.filter_kind == k) for k in ("market", "club")},
        "pending": pending,
        "banner": acc.requests_banner_text(me) if pending else "",
        "contacts": svc.recent_contacts(me),
    }


@dataclass
class Item:
    """One entry in a thread body: day separator, sender name, bubble, system card or rating prompt."""

    kind: str  # day | name | msg | system | rate
    text: str = ""
    m: Message | None = None
    mine: bool = False
    extra: dict = field(default_factory=dict)


def _items(me: User, t: Thread, msgs: list[Message]) -> list[Item]:
    items: list[Item] = []
    prev_day = None
    prev_sender = None
    names = t.kind in ("club", "group")
    for m in msgs:
        day = fmt.et(m.created_at).date()
        if day != prev_day:
            items.append(Item("day", fmt.day_separator(m.created_at)))
            prev_day, prev_sender = day, None
        if m.system:
            if m.system == "rating-request":
                if m.rating_for_id == me.pk and not m.rated and t.listing_id:
                    items.append(Item("rate", m.text, m, extra={"to": t.listing.seller_id}))
            else:
                items.append(Item("system", m.text, m))
            prev_sender = None
            continue
        mine = m.sender_id == me.pk
        if names and not mine and m.sender_id != prev_sender:
            items.append(Item("name", fmt.first_name(m.sender.name)))
        items.append(Item("msg", m.text, m, mine))
        prev_sender = m.sender_id
    return items


def _thread_ctx(me: User, t: Thread, prefill: bool = False) -> dict[str, Any]:
    row = svc.thread_row(me, t)
    other = svc.other_user(me, t)
    listing = t.listing if t.kind == "market" else None
    role = svc.market_role(me, t)
    can, why = svc.can_send(me, t)
    msgs = list(t.messages.select_related("sender").order_by("created_at"))
    connected = bool(other) and acc.are_connected(me, other)
    if other is not None:
        hint = svc.reply_hint(other)
        subline = (f"Connected · usually replies in {hint}" if hint else "Connected") if connected else ""
        since = svc.connected_since(me, other)
        d_subline = f"Connected since {fmt.month_day(since)}" if since else ""
    else:
        subline = d_subline = fmt.plural(svc.member_count(t), "member")
    prefill_text = ""
    if prefill and listing is not None and role == "buyer" and can and not msgs:
        prefill_text = f"Hi! Is the {listing.title} still available?"
    show_sold = bool(listing) and role == "seller" and not listing.is_sold and _has_template(MARK_SOLD)
    return {
        "t": t,
        "row": row,
        "other": other,
        "listing": listing,
        "spot": svc.short_spot(listing) if listing else "",
        "role": role,
        "can_send": can,
        "cant_reason": why,
        "items": _items(me, t, msgs),
        "quick": svc.quick_replies(me, t) if can else [],
        "subline": subline,
        "d_subline": d_subline,
        "muted": svc.is_muted(me, t),
        "is_group": t.kind in ("club", "group"),
        "prefill_text": prefill_text,
        "show_mark_sold": show_sold,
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
    if ctx["rows"]:
        first = ctx["rows"][0]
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
        append={"#m-bubbles": html, "#d-bubbles": html}, html=html,
    )


@require_POST
def read(request: HttpRequest, thread_id: str) -> HttpResponse:
    svc.mark_read(request.user, _thread_or_404(request.user, thread_id))
    return done(request)


@require_POST
def mute(request: HttpRequest, thread_id: str) -> HttpResponse:
    me = request.user
    t = _thread_or_404(me, thread_id)
    if t.kind not in ("club", "group"):
        return done(request, error="Only group chats can be muted.")
    on = request.POST.get("muted", "1") == "1"
    svc.set_muted(me, t, on)
    return done(request, toast="Chat muted" if on else "Chat unmuted", redirect=f"/messages/{t.pk}")


# ---------------------------------------------------------------- connections

@dataclass
class Person:
    user: User
    line: str
    when: datetime | None = None


def _search(me: User, q: str) -> list[dict[str, Any]]:
    people = (
        acc.visible_users(me).exclude(pk=me.pk).filter(onboarding_complete=True, name__icontains=q).order_by("name")[:20]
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
    received = [Person(c.from_user, acc.reason_line(me, c.from_user)) for c in acc.received_requests(me)]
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
    path("messages/<str:thread_id>", thread, name="thread"),
    path("messages/<str:thread_id>/send", send, name="send_message"),
    path("messages/<str:thread_id>/read", read, name="read_thread"),
    path("messages/<str:thread_id>/mute", mute, name="mute_thread"),
    path("connections", connections, name="connections"),
]
