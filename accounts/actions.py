"""Shared account actions used from many pages: connections, blocking, reports, notifications,
and sign-in / sign-out. Every view finishes with core.http.done() (JSON for fetch, redirect for forms)."""

import logging

from django.conf import settings
from django.contrib.auth import login, logout
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.http.request import split_domain_port
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from core.http import done, safe_next

from . import google
from . import services as svc
from .models import Connection, User

log = logging.getLogger(__name__)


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
    if settings.DEBUG and other.is_demo and svc.are_connected(request.user, other):
        return done(request, toast=f"Demo student accepted. You can message {other.first} now.", state="connected")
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
        try:
            svc.cancel_connection(request.user, c)
        except svc.ServiceError as e:
            return done(request, error=str(e))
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
def notifications_read_all(request: HttpRequest) -> HttpResponse:
    svc.mark_all_read(request.user)
    return done(request, toast="All notifications marked as read", reload=True)


def notification_open(request: HttpRequest, notification_id: int) -> HttpResponse:
    """Mark one of my notifications read and go to its page. Another student's ID just goes Home."""
    n = svc.mark_read(request.user, notification_id)
    href = n.href if n and n.href.startswith("/") and not n.href.startswith("//") else "/"
    return HttpResponseRedirect(href)


# ---------------------------------------------------------------- sign-in (Google)
#
# /welcome is the public landing page. Its "Continue with your BC Google account" buttons link to
# google_login, which sends the student to Google; Google sends them back to google_callback.
# The rules (verified @bc.edu only, nothing stored for anyone else) live in
# services.sign_in_with_google_profile(). See accounts/google.py and docs/google-auth.md.

GOOGLE_ERROR_KEY = "google_error"  # "config" (no client ID/secret in .env) or "network"


def _landing_context(request: HttpRequest, **extra) -> dict:
    from .landing import PHOTO_CREDITS

    return {"credits": PHOTO_CREDITS, "google_ready": google.is_configured(), **extra}


def welcome(request: HttpRequest) -> HttpResponse:
    nxt = request.GET.get("next") or ""
    if nxt:
        request.session["next"] = nxt
    error = request.session.pop(GOOGLE_ERROR_KEY, False)
    return render(request, "accounts/welcome.html", _landing_context(request, google_error=error))


def google_login(request: HttpRequest) -> HttpResponse:
    """Step 1: send the student to Google's sign-in page."""
    nxt = request.GET.get("next")
    if nxt:
        request.session["next"] = nxt
    if not google.is_configured():
        request.session[GOOGLE_ERROR_KEY] = "config"
        return HttpResponseRedirect("/welcome")
    return HttpResponseRedirect(google.build_login_url(request))


def google_callback(request: HttpRequest) -> HttpResponse:
    """Steps 2–4: Google sent the student back. Handle every way that can go."""
    # They closed or cancelled Google's page: back to the landing page, no message (spec §11.1).
    if request.GET.get("error"):
        return HttpResponseRedirect("/welcome")

    # `state` must match the one we saved. If not, this request didn't start on our site
    # (a forged login), or the session expired: start over.
    expected_state = request.session.pop(google.SESSION_STATE, None)
    nonce = request.session.pop(google.SESSION_NONCE, None)
    code = request.GET.get("code", "")
    if not code or not expected_state or request.GET.get("state") != expected_state:
        return HttpResponseRedirect("/welcome")

    try:
        token = google.exchange_code(request, code)
        claims = google.verify(token, nonce)
    except google.GoogleError:
        # The real cause (wrong secret, redirect_uri mismatch, network…) goes to the server console.
        log.warning("Google sign-in failed", exc_info=True)
        request.session[GOOGLE_ERROR_KEY] = "network"  # "Couldn’t reach Google…" banner
        return HttpResponseRedirect("/welcome")

    result = svc.sign_in_with_google_profile(
        email=claims.get("email", ""),
        email_verified=claims.get("email_verified") is True,
        hd=claims.get("hd", ""),
        name=claims.get("name", ""),
        picture=claims.get("picture", ""),
        given_name=claims.get("given_name", ""),
        family_name=claims.get("family_name", ""),
    )
    if result.user is None:
        # Not a verified bc.edu account. Nothing was stored. The email travels in the session,
        # never in the URL.
        request.session["blocked_email"] = result.blocked_email
        return HttpResponseRedirect("/welcome/blocked")

    nxt = request.session.pop("next", "")
    login(request, result.user, backend="django.contrib.auth.backends.ModelBackend")  # new session id
    from django.contrib import messages

    messages.success(request, f"Verified {result.user.email}")
    if result.is_new or result.user.needs_onboarding:
        return HttpResponseRedirect("/onboarding/year-major")
    return HttpResponseRedirect(safe_next(request, nxt, "/"))


def welcome_blocked(request: HttpRequest) -> HttpResponse:
    email = request.session.pop("blocked_email", "")
    if not email:
        return HttpResponseRedirect("/welcome")
    return render(request, "accounts/welcome_blocked.html", _landing_context(request, email=email))


@require_POST
def signout(request: HttpRequest) -> HttpResponse:
    logout(request)
    return HttpResponseRedirect("/welcome")


LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}
LOCAL_ADDRS = {"127.0.0.1", "::1"}


def dev_login(request: HttpRequest, user_id: str = "u_jordan") -> HttpResponse:
    """Development-only shortcut: sign in as a seeded student without Google OAuth.

    It skips sign-in entirely, so it only answers in DEBUG, on this machine (localhost, from a
    loopback address), and never for staff accounts. Anywhere else it is a 404."""
    host, _ = split_domain_port(request.get_host())
    if not (settings.DEBUG and host in LOCAL_HOSTS and request.META.get("REMOTE_ADDR") in LOCAL_ADDRS):
        raise Http404
    user = get_object_or_404(User, pk=user_id, is_staff=False, is_superuser=False)
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return HttpResponseRedirect("/clubs")


@require_POST
def delete_account(request: HttpRequest) -> HttpResponse:
    if not request.user.is_authenticated:
        return HttpResponseRedirect("/welcome")
    confirmation = request.POST.get("confirmation", "").strip()
    if confirmation != "DELETE MY ACCOUNT":
        return done(request, error="Type DELETE MY ACCOUNT to confirm.")
    user = request.user
    svc.delete_user_account(user)
    logout(request)
    return done(request, redirect="/welcome", toast="Your account has been permanently deleted.")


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
    try:
        svc.accept_connection(request.user, c)
    except svc.ServiceError as e:
        return done(request, error=str(e))
    return done(request, toast=f"You’re connected with {other.name}", state="connected")


@require_POST
def decline_from(request: HttpRequest, user_id: str) -> HttpResponse:
    other = get_object_or_404(User, pk=user_id)
    c = _pending_from(request.user, other)
    if c and c.to_user_id == request.user.pk:
        try:
            svc.decline_connection(request.user, c)
        except svc.ServiceError as e:
            return done(request, error=str(e))
    return done(request, state="none")
