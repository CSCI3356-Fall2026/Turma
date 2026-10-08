# Turma

The verified social platform for Boston College students: events, clubs, a campus marketplace,
messaging and connections. Built with Django 5.2 (server-rendered) and a small plain-JavaScript file.

## Run it locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env                    # then paste the Google Client ID and secret (ask the team)
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed --as you@bc.edu --name "Your N."   # demo data on your account
.venv/bin/python manage.py runserver
```

Open http://localhost:8000 and click **Continue with your BC Google account**. Only verified
`@bc.edu` Google accounts can sign in, and while the Google app is in Testing mode your email must be
listed as a test user in Google Cloud Console. See `docs/google-auth.md`.

The app runs on a **demo clock**: Fri Oct 17, 2025, 5:30pm ET, so "tonight" matches the mockups.
`seed` resets all data. Without `--as`, it loads the demo data for a sample student nobody can sign in as.

- Test the error states with `?fail=1` (turn off with `?fail=0`) and the offline bar with `?offline=1`.

## Tests

```bash
.venv/bin/python manage.py test
```

## More

- `docs/ARCHITECTURE.md` explains how the code is organized and the shared components.
- `docs/landing-page-copy.md` and `docs/landing-page-structure.md` describe the landing page.
- Landing page photos are from Wikimedia Commons under free licenses; credits are in the page footer
  and `accounts/landing.py`.
