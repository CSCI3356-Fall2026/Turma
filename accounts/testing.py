"""Test helper: simulate "Sign in with Google" without the internet.

It runs the real /auth/google/login and /auth/google/callback views and only replaces the two
calls that talk to Google (the code exchange and the token check) with a fake ID token's claims.
"""

from unittest import mock
from urllib.parse import parse_qs, urlparse

from django.test import Client, override_settings

FAKE_GOOGLE = {"GOOGLE_CLIENT_ID": "test-client.apps.googleusercontent.com", "GOOGLE_CLIENT_SECRET": "test-secret"}


def claims_for(email: str, *, verified: bool = True, hd: str | None = None, name: str = "Test Student",
               given_name: str | None = None, family_name: str | None = None) -> dict:
    domain = email.split("@")[-1]
    given, _, family = name.partition(" ")
    return {
        "email": email,
        "email_verified": verified,
        "hd": hd if hd is not None else (domain if domain == "bc.edu" else ""),
        "name": name,
        "given_name": given if given_name is None else given_name,
        "family_name": family if family_name is None else family_name,
        "picture": "",
    }


def google_sign_in(client: Client, email: str, *, next_url: str = "", **claim_overrides):
    """Go through the whole Google flow as `email`. Returns the callback response."""
    with override_settings(**FAKE_GOOGLE):
        login_url = "/auth/google/login" + (f"?next={next_url}" if next_url else "")
        r = client.get(login_url)
        params = parse_qs(urlparse(r["Location"]).query)
        state, nonce = params["state"][0], params["nonce"][0]
        claims = claims_for(email, **claim_overrides) | {"nonce": nonce}
        with mock.patch("accounts.google.exchange_code", return_value="fake-id-token"), \
             mock.patch("accounts.google.id_token.verify_oauth2_token", return_value=claims):
            return client.get("/auth/google/callback", {"code": "fake-code", "state": state})
