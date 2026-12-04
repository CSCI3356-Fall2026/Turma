"""Event mutations: create, edit, delete, RSVP and cancel RSVP.

Every action is POST-only and ends with core.http.done(), so fetch() callers get JSON and plain
forms get a redirect + toast. There are no GET pages yet; the events frontend adds those.
"""

from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from accounts.services import ServiceError
from core.clock import ET
from core.http import done

from . import services as svc
from .models import Event

FIELDS_FROM_POST = ("title", "description", "location", "price_note", "visibility")


def _event_or_404(request: HttpRequest, event_id: str) -> Event:
    ev = svc.get_visible(request.user, event_id)
    if ev is None:
        raise Http404
    return ev


def _parse_dt(value: str) -> datetime | None:
    """`<input type="datetime-local">` value ("2025-10-24T19:00"), read as Boston time."""
    try:
        dt = datetime.fromisoformat(value.strip())
    except (AttributeError, ValueError):
        return None
    return dt.replace(tzinfo=ET) if dt.tzinfo is None else dt


def parse_event_input(request: HttpRequest, base: Event | None = None) -> tuple[svc.EventInput, dict[str, str]]:
    """Build an EventInput from the form. When editing, fields left out of the POST keep their
    current values, so the frontend may send only what changed. Returns (input, parse errors)."""
    post, errors = request.POST, {}
    data = svc.EventInput()
    if base is not None:
        for f in svc.EVENT_FIELDS:
            setattr(data, f, getattr(base, f))
        data.interest_tags = list(base.interest_tags)
    for f in FIELDS_FROM_POST:
        if f in post:
            setattr(data, f, post.get(f, ""))
    if "host" in post:
        data.host_club_id = post.get("host") or None
    if "tags" in post:
        data.interest_tags = post.getlist("tags")
    for f in ("start", "end"):
        if f in post:
            value = _parse_dt(post.get(f, ""))
            if value is None and post.get(f):
                errors[f] = "Enter a valid date and time."
            setattr(data, f, value)
    if "price" in post:
        try:
            data.price = Decimal(post.get("price") or "0")
        except InvalidOperation:
            errors["price"] = "Enter a price like 5 or 7.50."
    if "capacity" in post:
        raw = (post.get("capacity") or "").strip()
        try:
            data.capacity = int(raw) if raw else None
        except ValueError:
            errors["capacity"] = "Capacity must be a whole number."
    data.flyer = request.FILES.get("flyer")
    return data, errors


def _fail(request: HttpRequest, errors: dict[str, str]) -> HttpResponse:
    return done(request, error=next(iter(errors.values())), errors=errors)


def _seat_info(me, ev: Event) -> dict:
    ev = svc.get_visible(me, ev.pk)  # re-read visibility and the annotated count
    if ev is None:
        return {}
    return {"state": svc.rsvp_state(me, ev), "going": ev.going, "spots_left": ev.spots_left,
            "waitlist_position": svc.waitlist_position(me, ev)}


@require_POST
def create(request: HttpRequest) -> HttpResponse:
    data, errors = parse_event_input(request)
    if errors:
        return _fail(request, errors)
    try:
        ev = svc.create_event(request.user, data)
    except svc.EventValidationError as e:
        return _fail(request, e.errors)
    return done(request, toast="Event posted", event_id=ev.pk)


@require_POST
def edit(request: HttpRequest, event_id: str) -> HttpResponse:
    ev = _event_or_404(request, event_id)
    data, errors = parse_event_input(request, base=ev)
    if errors:
        return _fail(request, errors)
    try:
        ev, promoted = svc.update_event(request.user, ev, data)
    except svc.EventValidationError as e:
        return _fail(request, e.errors)
    except ServiceError as e:
        return done(request, error=str(e), status=403)
    return done(request, toast="Event updated", event_id=ev.pk, promoted=len(promoted))


@require_POST
def delete(request: HttpRequest, event_id: str) -> HttpResponse:
    ev = _event_or_404(request, event_id)
    try:
        svc.delete_event(request.user, ev)
    except ServiceError as e:
        return done(request, error=str(e), status=403)
    return done(request, toast="Event deleted", deleted=event_id)


@require_POST
def rsvp(request: HttpRequest, event_id: str) -> HttpResponse:
    ev = _event_or_404(request, event_id)
    try:
        result = svc.rsvp(request.user, ev)
    except ServiceError as e:
        return done(request, error=str(e))
    toast = "You’re going" if result == "going" else "You’re on the waitlist"
    return done(request, toast=toast, **_seat_info(request.user, ev))


@require_POST
def cancel_rsvp(request: HttpRequest, event_id: str) -> HttpResponse:
    me = request.user
    ev = svc.get_visible(me, event_id)
    if ev is None:
        enrolled = Event.objects.filter(Q(rsvps__user=me) | Q(waitlist__user=me)).distinct()
        ev = get_object_or_404(enrolled, pk=event_id)
    svc.cancel_rsvp(me, ev)
    seat_info = _seat_info(me, ev)
    return done(request, toast="RSVP cancelled", redirect=None if seat_info else "/events", **seat_info)
