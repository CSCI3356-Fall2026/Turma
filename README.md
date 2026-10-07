# Turma

The verified social platform for Boston College students: events, clubs, a campus marketplace,
messaging and connections. Built with Django 5.2 (server-rendered) and a small plain-JavaScript file.

## Run it locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed        # wipes the DB and loads the demo data
.venv/bin/python manage.py runserver
```

Open http://127.0.0.1:8000. The landing page's "Continue with your BC Google account" button opens a
test-account picker until Google sign-in is connected:

| Account | What happens |
|---|---|
| `jdoe27@bc.edu` | Jordan, a returning student, goes to Home |
| `alex.m@gmail.com` | Not a bc.edu address, so it's blocked |
| `new.student29@bc.edu` | First login, goes through onboarding |

The app runs on a **demo clock**: Fri Oct 17, 2025, 5:30pm ET, so "tonight" matches the mockups.
Run `.venv/bin/python manage.py seed` any time to reset the data.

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
