"""Shared event actions: RSVP toggle (every RSVP button in the app), interested, comments, .ics, CSV."""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string
from django.views.decorators.http import require_POST

from accounts.services import ServiceError
from core.http import done

from . import services as svc
from .models import Event

STYLES = {"flyer", "card", "ticket", "cta", "desk", "onboard"}


def _visible_event(request: HttpRequest, event_id: str) -> Event:
    ev = get_object_or_404(Event, pk=event_id)
    if not svc.can_see(request.user, ev):
        from django.http import Http404

        raise Http404
    return ev


@require_POST
def rsvp(request: HttpRequest, event_id: str) -> HttpResponse:
    """One endpoint for every RSVP control: the server decides by state.
    open → going · going → cancel · full → waitlist · waitlist → leave waitlist."""
    ev = _visible_event(request, event_id)
    me = request.user
    state = svc.rsvp_state(me, ev)
    home = request.POST.get("home") == "1"
    try:
        if state == "going":
            svc.cancel_rsvp(me, ev)
            toast = "RSVP cancelled"
        elif state == "waitlist":
            svc.leave_waitlist(me, ev)
            toast = "You left the waitlist"
        elif state == "full":
            svc.join_waitlist(me, ev)
            toast = "You’re on the waitlist. We’ll tell you if a spot opens."
        elif state == "host":
            return done(request, error="You’re hosting this event.")
        else:
            svc.rsvp(me, ev)
            toast = "You’re in! Added to your calendar" if home else "You’re in. Added to your calendar"
    except ServiceError as e:
        return done(request, error=str(e))
    style = request.POST.get("style", "card")
    style = style if style in STYLES else "card"
    uid = request.POST.get("uid", "x")[:20]
    ev.refresh_from_db()
    html = render_to_string(
        "components/rsvp_button.html",
        {"ev": ev, "state": svc.rsvp_state(me, ev), "style": style, "uid": uid,
         "confirm": request.POST.get("confirm", ""), "home": home},
        request=request,
    )
    return done(
        request, toast=toast, replace={f"#rsvp-{uid}-{ev.pk}-{style}": html},
        going=ev.going_count, going_line=svc.going_line(me, ev), state=svc.rsvp_state(me, ev),
    )


@require_POST
def interested(request: HttpRequest, event_id: str) -> HttpResponse:
    ev = _visible_event(request, event_id)
    on = svc.toggle_interested(request.user, ev)
    return done(request, toast="Saved to your calendar as Interested" if on else "Removed from Interested", on=on)


@require_POST
def comment(request: HttpRequest, event_id: str) -> HttpResponse:
    ev = _visible_event(request, event_id)
    try:
        c = svc.add_comment(request.user, ev, request.POST.get("text", ""))
    except ServiceError as e:
        return done(request, error=str(e))
    html = render_to_string("components/event_comment.html", {"c": c}, request=request)
    return done(request, append={f".ev-comments-{ev.pk}": html}, remove=[f".ev-nocomments-{ev.pk}"])


def ics(request: HttpRequest, event_id: str) -> HttpResponse:
    ev = _visible_event(request, event_id)
    resp = HttpResponse(svc.ics_for([ev]), content_type="text/calendar; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{ev.pk}.ics"'
    return resp


def calendar_ics(request: HttpRequest) -> HttpResponse:
    """All agenda items (or ?only=going for 'Add all to Google or Apple Calendar')."""
    items = svc.agenda(request.user)
    if request.GET.get("only") == "going":
        items = [i for i in items if i.badge == "Going"]
    resp = HttpResponse(svc.ics_for([i.event for i in items]), content_type="text/calendar; charset=utf-8")
    resp["Content-Disposition"] = 'attachment; filename="turma-calendar.ics"'
    return resp


def rsvps_csv(request: HttpRequest, event_id: str) -> HttpResponse:
    ev = _visible_event(request, event_id)
    if not svc.is_host(request.user, ev):
        return HttpResponse(status=403)
    resp = HttpResponse(svc.rsvp_csv(ev), content_type="text/csv; charset=utf-8")
    slug = "".join(ch if ch.isalnum() else "-" for ch in ev.title.lower()).strip("-")
    resp["Content-Disposition"] = f'attachment; filename="{slug}-rsvps.csv"'
    return resp
