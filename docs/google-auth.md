# Sign in with Google: how Turma does it

Turma has no passwords. Every student signs in with their Boston College Google account, and only
verified `@bc.edu` accounts get in. This page explains the flow, the code and the security checks.

## The flow

```
 Student's browser              Turma (Django)                       Google
 ─────────────────              ──────────────                       ──────
 1. clicks "Continue with  ──▶  /auth/google/login
    your BC Google account"     makes random `state` + `nonce`,
                                saves them in the session
                           ◀──  redirect to Google's sign-in page
 2. signs in on Google's   ─────────────────────────────────────▶  checks the password
    own page (Turma never                                           (Turma never sees it)
    sees the password)     ◀─────────────────────────────────────  redirect back with a
                                                                    one-time `code` + `state`
 3.                        ──▶  /auth/google/callback
                                checks `state` matches the session
                                sends `code` + client secret  ──────▶  token endpoint
                                                              ◀──────  signed ID token
 4.                             verifies the ID token (signature,
                                our client ID, issuer, expiry, nonce)
                                checks: email ends in @bc.edu,
                                email_verified, hd == "bc.edu"
                           ◀──  BC student → onboarding / Home
                                anything else → "not a BC account"
                                page, nothing stored
```

## The code

| File | What it does |
|---|---|
| `accounts/google.py` | Talks to Google. `build_login_url()` builds the sign-in link and saves `state`/`nonce`. `exchange_code()` trades the one-time code for an ID token using the client secret. `verify()` uses Google's `google-auth` library to check the token's signature, audience, issuer and expiry, then checks the nonce. |
| `accounts/actions.py` | `google_login` sends the student to Google. `google_callback` handles every way they can come back: cancelled, forged `state`, Google unreachable, a non-BC account, or success. |
| `accounts/services.py` | `sign_in_with_google_profile()` makes the final decision: all of `@bc.edu`, `email_verified` and `hd == "bc.edu"` must be true. Otherwise it returns "blocked" and stores nothing. Otherwise it finds the student, or creates a new one who then goes through onboarding. |
| `accounts/urls.py` | The two routes: `/auth/google/login` and `/auth/google/callback`. |
| `core/middleware.py` | Lets signed-out visitors reach `/auth/…`; everything else requires sign-in. |
| `turma/settings.py` | Reads `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` from the environment. Local development can use an untracked `.env`. |
| `accounts/testing.py`, `accounts/test_google.py` | Tests that simulate Google, so they run without the internet. |

## Security checks (and what each one stops)

| Check | Stops |
|---|---|
| Google handles the password | Turma can't leak passwords it never had |
| `state` must match the session, and works once | Forged logins started from another site (CSRF) |
| `nonce` must match the one in the ID token | Replaying a token stolen from an earlier sign-in |
| Code is exchanged server-to-server with the client secret | Anyone else turning an intercepted code into a login |
| ID token signature, audience, issuer and expiry are verified | Fake or expired tokens, and tokens issued for other apps |
| `@bc.edu` + `email_verified` + `hd == "bc.edu"` checked on the server | Non-BC accounts. The `hd=bc.edu` in the login link is only a hint anyone could remove |
| Blocked accounts aren't saved | Keeping data about people who can't use Turma |
| `login()` starts a new session | Session fixation |

**Rotate the previously committed secret.** Add a replacement secret in Google Cloud Console,
update `GOOGLE_CLIENT_SECRET` in Vercel Production and redeploy. After verifying BC sign-in on
the new deployment, revoke the old secret. Earlier Git revisions still contain it.

## Setup

1. Google Cloud Console → **Google Auth Platform**: app name Turma, audience **External**, publishing
   status **In production** (Audience → Publish app). Turma only asks for `openid email profile`, so
   Google needs no review. Don't leave it in **Testing**: then only listed test users can sign in.
   Google can't restrict sign-in to bc.edu for us (that's the *Internal* audience, which needs a BC-owned
   project), so the `@bc.edu` check happens in `accounts/services.py`.
2. **Clients → Create client → Web application**, with these Authorized redirect URIs:
   `http://localhost:8000/auth/google/callback` and `http://127.0.0.1:8000/auth/google/callback`.
3. For local OAuth, copy `.env.example` to `.env` and set the development client ID and secret.
   For a local demo without OAuth, run `python manage.py seed` and visit `/dev/login` on localhost.
4. Optional, for demos: `python manage.py seed --as you@bc.edu --name "Your N."` gives the demo
   student's clubs, RSVPs, connections and messages to your account.
