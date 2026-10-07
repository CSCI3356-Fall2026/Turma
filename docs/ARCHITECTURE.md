# Turma — how the code is organized

Turma is a server-rendered **Django 5.2** app. Django renders every page and a small plain-JavaScript
file (`static/js/turma.js`) adds the interactive behaviors. There is no front-end framework or build step.

The product spec is `BUILD-SPEC.md` (in `swe-design-deliverable-1/`). The look comes from the approved
mockups. `static/css/turma.css` is the mockups' stylesheet **verbatim**, and the markup uses the same class names.

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed          # wipes the DB and loads the demo dataset (spec §9)
.venv/bin/python manage.py runserver
```

Open http://127.0.0.1:8000. Sign in with the dev accounts on `/welcome`:
- `jdoe27@bc.edu` is Jordan, a returning student.
- `alex.m@gmail.com` is blocked because it isn't a bc.edu address.
- `new.student29@bc.edu` is a first login, so it goes through onboarding.

**Demo clock.** The app believes it is **Fri Oct 17, 2025, 5:30pm ET**. The clock advances in real time from server start, so "tonight" and "this week" match the mockups. Set `DEMO_CLOCK=off` to use the real time.

**Test modes.**
- `?fail=1` makes data views render their error state and makes every action fail. `?fail=0` turns it off.
- `?offline=1` shows the offline bar.

Both settings stick for the session.

## Apps

| App | Owns |
|---|---|
| `core` | Demo clock, formatters (`fmt.py`), icons, constants, template tags, middleware, shell context, Calendar, Search, 404, `seed` command |
| `accounts` | `User`, connections, notifications, reports, blocking, sign-in, onboarding, profile, settings |
| `feed` | Posts, likes and comments; Home and New post |
| `events` | Events, RSVPs, waitlist, interested, comments, calendar agenda, reminders, .ics |
| `clubs` | Clubs, memberships, join requests, alerts, files, announcements |
| `market` | Listings, photos, saves, mark as sold, ratings |
| `messaging` | Threads, messages, read state; Messages and Connections pages |

Each app has three layers:
- **`models.py`** holds the data.
- **`services.py`** holds the business rules. Views never re-implement a rule; they call a service.
- **`actions.py` and `views.py`** handle the web side:
  - `actions.py` holds the shared POST endpoints used from many pages (Like, RSVP, Follow, Save, Connect, Report, Block).
  - `views.py` holds the page views. Each app's `urls.py` lists the actions first, then `*views.urlpatterns`.

Rules that cross apps live in one place each:
- `accounts.services.notify()` delivers every notification. It respects preferences and logs a mock email.
- `accounts.services.relation()` answers connected / sent / received / none.
- The privacy checks are `can_see_bio`, `can_see_major` and `can_see_connection_details`.
- `ServiceError(message)` means a rule was broken. Its message is the user-facing error toast.

## One page, two layouts

Every page template extends `templates/base.html` and fills **both** layouts:
- The mobile shell is the 390px phone design.
- The desktop shell is the 1280px design.

CSS shows one of them: below 768px you get mobile, otherwise desktop (`static/css/app-shell.css`).

```django
{% extends "base.html" %}
{% block title %}Events{% endblock %}

{% block m_header %}<div class="mhdr">…</div>{% endblock %}
{% block mobile %} … phone content (inside .pbody) … {% endblock %}
{% block m_overlays %} … sheets with ids starting "m-" … {% endblock %}

{% block d_body_class %}two{% endblock %}          {# .dbody grid: "" = 220|1fr|280, "two" = 260|1fr, "one" #}
{% block desktop %} … desktop content … {% endblock %}
{% block d_overlays %} … modals / dropdowns with ids starting "d-" … {% endblock %}
```

Other blocks:
- `m_class` adds a class to the mobile shell (`no-nav`, `club-page`).
- `tabbar` can be emptied for screens with no tab bar. Also set `tabbar_state` to `off` on those screens.
- `m_under_header` holds full-width tabs that sit directly under the header.
- `m_body_attrs` and `d_body_attrs` take inline styles, for example `style="padding:0;gap:0"`.

Both layouts are in the DOM at once, so **ids must be unique**. Prefix them `m-` and `d-`.

Shared context, available in every template:
- `me` is the signed-in user.
- `shell.tab` and `shell.side` are the active nav items.
- `shell.has_unseen`, `shell.notifications`, `shell.dock_rows`, `shell.unread_threads` and `shell.pending_requests` drive the badges and panels.
- `shell.trending` is the "Trending at BC" list.
- `fail_mode` and `offline` are the test-mode flags.

## Template tags (always loaded)

`{% icon "ticket" %}`, `{% vt %}` (verified check), `{% avatar user %}`, `{% avatar club "lg" %}`,
`{% avatar icon="users" color="c2" %}`, `{% qs request page=2 %}`.

Formatter filters from `core/fmt.py`, written exactly as the spec writes them:
- **Times:** `rel_short` (20m), `rel_ago` (2m ago), `rel_notif`, `time_text` (7pm), `eyebrow` (SAT · 8PM).
- **Dates:** `date_tile`, `flyer_date`, `when_short`, `long_date`/`day_range`/`range_with` (each takes the end as its argument).
- **Text and numbers:** `name_year` (Amara K. ’29), `money` ($40 / Free), `compact_count` (1.2k), `plural_of`, `major_short`.

## Shared components (`templates/components/`)

| Component | Use |
|---|---|
| `club_post.html` | The one post card (`c` = `feed.services.PostCard`, `p` = "m"/"d", `on_club`) |
| `rsvp_button.html` | Every RSVP control (`ev`, `state`, `style` flyer/card/ticket/cta/desk/onboard, `uid`) → POST `/events/<id>/rsvp` |
| `follow_button.html` | Every Follow control (`club`, `member`, `requested`, `style` post/first/card/onboard/sm, `uid`) |
| `tile.html` | Listing tile with save heart (`item`, `saved`, `variant`) |
| `evrow.html`, `evcard.html`, `flyer_top.html` | Event row, infinite-list card, flyer art + date badge + price |
| `date_tile.html`, `cal.html` | Date tile; month calendar (build context with `core.views_helpers.calendar_context`) |
| `person_row.html` | Person + the right Connect / Pending / Accept / Message action |
| `confirm.html` | Generic confirm sheet/modal for `<form data-confirm="id">` |
| `shared_overlays.html` | Report, Block, Leave and Safety-tips overlays. Already in `base.html`. Open them with `data-report="listing:l_1"`, `data-block="u_1" data-block-name="Dana L."`, `data-safety` |

## Actions: every button works with or without JavaScript

Mutating views finish with `core.http.done(request, toast=…, error=…, redirect=…, **data)`:
- A `fetch()` from turma.js gets JSON back.
- A plain form post gets a redirect plus a toast.

On the template side:
- Add `data-ajax` to a form to send it with fetch.
- Add `<input type="hidden" name="_err" value="Couldn’t RSVP…">` to give the specific error copy.

The full `data-` attribute API is documented at the top of `static/js/turma.js`:
- **Overlays:** `data-open`, `data-close`
- **Tabs and filters:** `data-tabs`, `data-f`
- **Inputs:** `data-chips`, `.switch`, `.chk`, `data-stars`
- **Lists and counts:** `data-infinite`, `data-count-url`
- **Sharing:** `data-share`, `data-copy`
- **Messages:** `data-insert`

## Sign-in

`/welcome` is the public landing page (`templates/accounts/welcome.html`, `static/css/landing.css`).
Until Google sign-in is connected, its "Continue with your BC Google account" buttons open a test-account
picker. To connect Google: verify the ID token, then call
`accounts.services.sign_in_with_google_profile(email, email_verified, hd, name, picture)`. That is the
same function the test picker uses, and it enforces the @bc.edu + verified + `hd` rule.
