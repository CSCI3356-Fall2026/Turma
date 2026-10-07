"""Shared account actions used from many pages: connections, blocking, reports, notifications,
and sign-in / sign-out. Every view finishes with core.http.done() (JSON for fetch, redirect for forms)."""

from django.contrib.auth import login, logout
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from core.constants import DEV_ACCOUNTS
from core.http import done, safe_next

from . import services as svc
from .models import Connection, User


# ---------------------------------------------------------------- connections

@require_POST
def connect(request: HttpRequest, user_id: str) -> HttpResponse:
    other = get_object_or_404(User, pk=user_id)
    note = request.POST.get("note", "")
    try:
        rel_before = svc.relation(request.user, other)
        svc.request_connection(request.user, other, note)
    except svc.ServiceError as e:
        return done(request, error=str(e))
    if rel_before == "received":
        return done(request, toast=f"You’re connected with {other.name}", state="connected")
    return done(request, toast=request.POST.get("_ok") or "Request sent", state="sent")


@require_POST
def accept(request: HttpRequest, connection_id: int) -> HttpResponse:
    c = get_object_or_404(Connection, pk=connection_id)
    try:
        svc.accept_connection(request.user, c)
    except svc.ServiceError as e:
        return done(request, error=str(e))
    return done(request, toast=f"You’re connected with {c.from_user.name}", state="connected")


@require_POST
def decline(request: HttpRequest, connection_id: int) -> HttpResponse:
    c = get_object_or_404(Connection, pk=connection_id)
    try:
        svc.decline_connection(request.user, c)
    except svc.ServiceError as e:
        return done(request, error=str(e))
    return done(request, state="none")


@require_POST
def cancel(request: HttpRequest, connection_id: int) -> HttpResponse:
    c = get_object_or_404(Connection, pk=connection_id)
    try:
        svc.cancel_connection(request.user, c)
    except svc.ServiceError as e:
        return done(request, error=str(e))
    return done(request, toast="Request cancelled", state="none")


@require_POST
def cancel_to(request: HttpRequest, user_id: str) -> HttpResponse:
    """Cancel my pending request to a person (used where the connection id isn't handy)."""
    other = get_object_or_404(User, pk=user_id)
    c = svc.connection_with(request.user, other)
    if c and c.status == Connection.PENDING and c.from_user_id == request.user.pk:
        c.delete()
    return done(request, toast="Request cancelled", state="none")


@require_POST
def remove(request: HttpRequest, user_id: str) -> HttpResponse:
    other = get_object_or_404(User, pk=user_id)
    svc.remove_connection(request.user, other)
    return done(request, toast=f"Removed {other.name}", state="none")


# ---------------------------------------------------------------- safety

@require_POST
def block(request: HttpRequest, user_id: str) -> HttpResponse:
    other = get_object_or_404(User, pk=user_id)
    if other.pk == request.user.pk:
        return done(request, error="You can’t block yourself.")
    svc.block(request.user, other)
    return done(request, toast=f"Blocked {other.name}", redirect=request.POST.get("next") or "/")


@require_POST
def unblock(request: HttpRequest, user_id: str) -> HttpResponse:
    other = get_object_or_404(User, pk=user_id)
    svc.unblock(request.user, other)
    return done(request, toast=f"Unblocked {other.name}")


@require_POST
def report(request: HttpRequest) -> HttpResponse:
    try:
        svc.report(
            request.user, request.POST.get("target_type", "problem"), request.POST.get("target_id", ""),
            request.POST.get("reason", ""), request.POST.get("details", ""),
        )
    except svc.ServiceError as e:
        return done(request, error=str(e))
    return done(request, toast="Thanks. We’ll review this within 24 hours.")


# ---------------------------------------------------------------- notifications

@require_POST
def notifications_seen(request: HttpRequest) -> HttpResponse:
    svc.mark_all_seen(request.user)
    return done(request)


def notification_open(request: HttpRequest, notification_id: int) -> HttpResponse:
    n = svc.mark_read(request.user, notification_id)
    return HttpResponseRedirect(n.href if n else "/")


# ---------------------------------------------------------------- sign-in
#
# /welcome is the public landing page. Real Google sign-in isn't connected yet: until it is,
# "Continue with your BC Google account" opens the dev account picker (spec §3.1), which calls the
# same sign_in_with_google_profile() service a real Google callback should call.

def welcome(request: HttpRequest) -> HttpResponse:
    from .landing import DEV_PICKER, PHOTO_CREDITS

    nxt = request.GET.get("next") or request.session.get("next") or ""
    return render(request, "accounts/welcome.html", {"accounts": DEV_PICKER, "next": nxt, "credits": PHOTO_CREDITS})


@require_POST
def welcome_dev(request: HttpRequest) -> HttpResponse:
    email = request.POST.get("email", "")
    account = next((a for a in DEV_ACCOUNTS if a["email"] == email), None)
    if account is None:
        return HttpResponseRedirect("/welcome")
    result = svc.sign_in_with_google_profile(
        email=account["email"], email_verified=True, hd=account["email"].split("@")[1], name=account["name"],
    )
    if result.user is None:
        request.session["blocked_email"] = result.blocked_email  # passed like router state, never in the URL
        return HttpResponseRedirect("/welcome/blocked")
    login(request, result.user, backend="django.contrib.auth.backends.ModelBackend")
    from django.contrib import messages

    messages.success(request, f"Verified {result.user.email}")
    if result.is_new or result.user.needs_onboarding:
        return HttpResponseRedirect("/onboarding/year-major")
    nxt = request.POST.get("next") or request.session.pop("next", "")
    return HttpResponseRedirect(safe_next(request, nxt, "/"))


def welcome_blocked(request: HttpRequest) -> HttpResponse:
    email = request.session.pop("blocked_email", "")
    if not email:
        return HttpResponseRedirect("/welcome")
    from .landing import DEV_PICKER, PHOTO_CREDITS

    return render(request, "accounts/welcome_blocked.html", {"email": email, "accounts": DEV_PICKER, "credits": PHOTO_CREDITS})


@require_POST
def signout(request: HttpRequest) -> HttpResponse:
    logout(request)
    return HttpResponseRedirect("/welcome")


# Person-based variants (rows that know the person, not the connection id).

def _pending_from(me, other):
    c = svc.connection_with(me, other)
    return c if c and c.status == Connection.PENDING else None


@require_POST
def accept_from(request: HttpRequest, user_id: str) -> HttpResponse:
    other = get_object_or_404(User, pk=user_id)
    c = _pending_from(request.user, other)
    if not c or c.to_user_id != request.user.pk:
        return done(request, error="That request isn’t available anymore.")
    svc.accept_connection(request.user, c)
    return done(request, toast=f"You’re connected with {other.name}", state="connected")


@require_POST
def decline_from(request: HttpRequest, user_id: str) -> HttpResponse:
    other = get_object_or_404(User, pk=user_id)
    c = _pending_from(request.user, other)
    if c and c.to_user_id == request.user.pk:
        c.delete()
    return done(request, state="none")
