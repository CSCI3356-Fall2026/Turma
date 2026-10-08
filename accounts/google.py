"""Sign in with Google: the OAuth 2.0 authorization code flow with OpenID Connect.

The whole flow, in order (see docs/google-auth.md for a diagram):

1. build_login_url()  — send the student to Google's sign-in page with two random one-time values
                         (state, nonce) that we also keep in their session.
2. Google sends them back to /auth/google/callback with a one-time `code` and our `state`.
3. exchange_code()    — our server trades the code for an ID token, proving it's us with the
                         client secret (which never leaves the server).
4. verify()           — check the ID token is really signed by Google, issued for our app, not
                         expired, and carries our nonce. Then accounts.services decides whether
                         the account is a verified @bc.edu student.
"""

import secrets
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.http import HttpRequest
from google.auth import exceptions as google_exceptions
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPES = "openid email profile"  # name, email and photo only — nothing else

SESSION_STATE = "google_state"
SESSION_NONCE = "google_nonce"


class GoogleError(Exception):
    """Google couldn't be reached, or sent back something we can't trust."""


def is_configured() -> bool:
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


def redirect_uri(request: HttpRequest) -> str:
    """Where Google sends the student back. Must exactly match an Authorized redirect URI in
    Google Cloud Console (we registered both localhost and 127.0.0.1 on port 8000)."""
    return request.build_absolute_uri("/auth/google/callback")


def build_login_url(request: HttpRequest) -> str:
    """Step 1: the link to Google's sign-in page."""
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    request.session[SESSION_STATE] = state
    request.session[SESSION_NONCE] = nonce
    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": redirect_uri(request),
        "response_type": "code",      # "send me back a one-time code"
        "scope": SCOPES,
        "state": state,               # we check this comes back unchanged (blocks forged logins)
        "nonce": nonce,               # Google copies this into the ID token (blocks replayed tokens)
        "hd": "bc.edu",               # show bc.edu accounts first. Only a hint: the server enforces it.
        "prompt": "select_account",   # always let them pick, so "Try a different account" works
    }
    return f"{AUTH_URL}?{urlencode(params)}"


def exchange_code(request: HttpRequest, code: str) -> str:
    """Step 3: trade the one-time code for an ID token (server to server)."""
    try:
        r = requests.post(
            TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "redirect_uri": redirect_uri(request),
                "grant_type": "authorization_code",
            },
            timeout=10,
        )
        r.raise_for_status()
        return r.json()["id_token"]
    except (requests.RequestException, KeyError, ValueError) as e:
        raise GoogleError("token exchange failed") from e


def verify(token: str, expected_nonce: str | None) -> dict:
    """Step 4: Google's library checks the signature against Google's public keys, that the
    token was issued for OUR client ID (aud), by Google (iss), and hasn't expired (exp).
    Returns the claims: email, email_verified, hd, name, picture, …"""
    try:
        claims = id_token.verify_oauth2_token(token, google_requests.Request(), settings.GOOGLE_CLIENT_ID)
    except (ValueError, google_exceptions.GoogleAuthError) as e:  # bad token, or Google's keys unreachable
        raise GoogleError("invalid ID token") from e
    if not expected_nonce or claims.get("nonce") != expected_nonce:
        raise GoogleError("nonce mismatch")
    return claims
