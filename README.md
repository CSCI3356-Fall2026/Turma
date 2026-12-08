# Turma

A verified student community for Boston College, built with Django 5.2,
server-rendered templates, and plain JavaScript.

The current implementation includes the landing page, Google sign-in, onboarding,
a Home feed of upcoming events, events with RSVPs and waitlists, clubs,
messaging/connections, profiles, and settings. Marketplace and Calendar are
reserved for future team development; their navigation items remain visible as
disabled placeholders with no destination. The landing page keeps its original
product vision and campus photos.

## Run locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver
```

For a local demo, run `.venv/bin/python manage.py seed` and open
http://localhost:8000/dev/login. To test real BC Google sign-in locally, copy
`.env.example` to `.env` and configure a development OAuth client. See
[Google sign-in](docs/google-auth.md).

Onboarding collects a photo, academic programs and interests, then offers people
to connect with. Club selection is no longer a step. Home is the feed of upcoming
events (All / For you / Friends). Student posts were retired from the interface; their
data and models are kept. Messaging supports direct and group chats between accepted
connections.

## Deploy to Vercel

1. Connect a hosted Postgres database to the Vercel project and set its pooled
   `DATABASE_URL` in the **Production** environment. Neon can set this
   automatically. If the integration supplies `DATABASE_URL_UNPOOLED`, the
   production build uses it for `manage.py migrate --noinput`.
2. Set `DJANGO_DEBUG=0`, a generated `DJANGO_SECRET_KEY`,
   `DJANGO_ALLOWED_HOSTS=turma-weld.vercel.app`, and
   `SITE_URL=https://turma-weld.vercel.app` in **Production**.
3. Add `https://turma-weld.vercel.app/auth/google/callback` to the OAuth client's
   authorized redirect URIs in Google Cloud Console. Set `GOOGLE_CLIENT_ID` and
   `GOOGLE_CLIENT_SECRET` in Vercel's **Production** environment.
4. Deploy to Production. Vercel runs the database migrations before publishing
   the deployment and collects static assets automatically. A fresh database is
   initialized with the schema. Local SQLite data stays on the local machine.

## Events

- **Home** (`/`) lists upcoming events as cards: banner (the flyer, or Gasson Hall), date
  tile, tags, title, the first sentence of the description, date and time, and the host.
  Hovering a banner shows the whole image.
- **RSVP** is one button per card: RSVP, Join waitlist (full), Going, Waitlist #N, Edit (your
  own event) or Ended. When a seat opens, the waitlist moves up automatically.
- **Past events** stay on the Past lists and calendar for 30 days. After that they're hidden but
  kept (with their RSVPs) for analytics; only their flyer image is deleted.
- **My Events** (`/events`) has Going, Waitlist and Hosting tabs. Profiles show the events a
  student RSVP'd to under **Upcoming**.
- **New event** (sidebar, mobile +) opens the form in an overlay; editing opens the same
  form. Events are 1 hour unless an end time is set, start by 10:30 PM and end the same day.
  Tags: 1 to 3, from recently used, popular or search.
- Rules live in `events/services.py`; the backend API is described in
  `docs/events-backend-handoff.txt`. Clubs can host events once the clubs feature registers
  `EVENTS_CLUB_DIRECTORY` (handoff section 7).

## Dashboards

- **Your dashboard** (sidebar, or the account menu on mobile) shows the events you went to and
  the ones you hosted, for a period you pick (past 30/90 days, this semester, this school year, 12 months, all
  time or custom), compared with the period before or the same dates last year. Filter by club,
  interest or one of your events.
- **Club insights** (the Insights button on a club page, officers only) shows membership over
  time, who the members are, who comes to events and where the club could branch out. Filter by
  event, class year or interest. Privacy rules are in `docs/ARCHITECTURE.md` (Analytics).
- `manage.py seed` includes a year of past club events, RSVPs and former members, so the charts
  have something to show; sign in with `/dev/login` (Jordan) and pick **Past 12 months**.

## Notifications

Students are notified of connection requests (and accepted requests), new messages, and RSVPs
and waitlist joins on events they created. In **Settings → Notifications** each type is
delivered **In-app**, by **Email**, or **Both**. Connection requests default to Both and are
emailed immediately; messages and events default to In-app. The bell shows an unread count on
every page; opening a notification marks it read and goes to the requests page, the
conversation or the event. Notifications name people as "First L." only and never
include message text or anything limited to connections.

Every email is saved before it is sent. Failed sends are logged, kept as "failed" rows in the
admin (**Accounts → Email logs**) and retried. Run this every few minutes (e.g. with cron): it
retries failed emails (up to 5 attempts) and emails students about messages still unread after
10 minutes, grouped by sender. Overlapping runs are safe.

```bash
.venv/bin/python manage.py send_notification_emails
```

In production, `.github/workflows/notification-emails.yml` runs it every 10 minutes by POSTing to
`/internal/cron/notifications` with `Authorization: Bearer $CRON_SECRET`. Set `CRON_SECRET` (any long
random string) in Vercel Production and as a repo secret, and set the repo variable `SITE_URL` to the
production URL. Without `SITE_URL` the workflow skips; without `CRON_SECRET` the endpoint refuses.

`send_message_emails` still works as the old name. Use `DEMO_CLOCK=off` for both the server and
the scheduled command, because the demo clock restarts in each process.
Emails print to the `runserver` console by default. To really send them, set `EMAIL_HOST`,
`EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` and `SITE_URL` (used for links) in `.env`.

Optional demo data:

```bash
.venv/bin/python manage.py seed --as you@bc.edu --name "Your N."
```

`seed` resets existing demo data. Skip it to start with an empty project database.
It now creates only student profiles, connections, student posts, and one direct
conversation. Seeded dates are relative to when you run it, so there are always upcoming
and recently past events. The app uses the real clock (`DEMO_CLOCK=off` in `.env`); set
`DEMO_CLOCK=on` for the demo clock (October 17, 2025 at 5:30pm ET), and reseed after switching. Session flags `?fail=1` and `?offline=1` still
exercise error/offline states; set either to `0` to clear it.

To add a separate, persistent **Demo Student** for local connections and messaging, run:

```bash
.venv/bin/python manage.py create_demo_student
```

This command is safe to repeat and works only with `DEBUG=1`. The labeled student
appears first under **Connections → Sent → People you may know**. Requesting them
accepts immediately and unlocks messaging. Run this after `seed` if you reset the
demo database.

## Existing databases

Back up the database and uploads before upgrading. `migrate` preserves students,
student-authored posts, connections, and messages, but **drops events, clubs,
marketplace data, club-authored posts, and retired feature preferences**.
Existing marketplace conversations become direct chats; club conversations become
group chats with their members preserved. Restoring the pre-upgrade database
backup is required to recover retired feature data.

The `clubs/`, `events/`, and `market/` packages contain only historical migrations
and minimal app registrations. Keep them installed so both fresh databases and
older project databases can migrate correctly. They expose no feature models,
services, pages, or actions.

## Tests and documentation

```bash
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python manage.py test --noinput
node --test tests/js/connections.test.cjs
```

Browser tests (`turma/test_browser.py`, real Chromium via Playwright) run as part of the suite
once Playwright is installed, and are skipped otherwise:

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m playwright install chromium
HEADED=1 .venv/bin/python manage.py test turma.test_browser  # watch the browser
```

- [Architecture](docs/ARCHITECTURE.md)
- [Cleanup scope, contributor preservation, migrations and verification](docs/RESET-ASSESSMENT.md)
- [Approved reset design](docs/superpowers/specs/2026-10-28-project-reset-design.md)
- [Landing page structure](docs/landing-page-structure.md) and [copy](docs/landing-page-copy.md)

Landing photos retain their original licenses and attribution in the footer,
[photo credits](/credits), and `accounts/landing.py`.
