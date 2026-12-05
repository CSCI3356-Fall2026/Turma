# Turma architecture after the project reset

Django 5.2 renders both mobile and desktop layouts. Plain JavaScript adds overlays,
forms, chips, feed tabs, likes, comments, photo previews, and messaging behavior.
There is no frontend framework or build step. See [local setup](../README.md).

## Active apps

| App | Owns |
| --- | --- |
| `accounts` | BC Google OAuth, user profiles, four-step onboarding, connections, blocking, notifications, reports, settings and account deletion |
| `feed` | Student posts, links, interest tags/filters, feed suggestions, likes and comments |
| `messaging` | Direct/group conversations, connection permissions, message history, read state, muting, inbox and Connections page |
| `events` | Backend only (no pages yet): event CRUD, RSVP with capacity waitlist, visibility, filters, profile upcoming events, and the club/group hosting hook. See [events handoff](events-backend-handoff.txt) |
| `analytics` | Dashboards, no models: `/dashboard` (yours) and `/clubs/<id>/insights` (officers). See [Analytics](#analytics) |
| `core` | Clock, shared formatting/icons/profile choices, request gates, shell context, photo credits, 404 and optional demo seed command |

Models hold persisted state; services implement rules; views/actions handle HTTP.
App URL modules are included by `turma/urls.py`. The homepage at `/` is registered
last. `/welcome` is public; authenticated pages use the existing sign-in and
class-year/major onboarding gate. Onboarding proceeds through Google login,
year/major, interests, and people. The Google callback still verifies state,
nonce, token signature, verified email and the BC domain.

`accounts.services` owns connection relationships, privacy checks, notifications,
and account deletion. Devan's profile name/photo/program/interest improvements
and Jack's privacy/account-deletion behavior are retained. The academic interest
hint mapping moved from the retired club service to `core/programs.py`.

## Homepage and messages

Home uses student-authored posts only. Friends includes the student and accepted
connections. Suggested matches other students' post tags to the viewer's interests;
All retains a small suggestion mix. Interest filters persist in the session.
There are no event, club or marketplace queries or widgets.

Direct chats and groups use explicit participants. Sending requires accepted
connections and respects blocks. New groups require at least two other accepted
connections and a name. Deleting an account deletes its owned groups and direct
chats, removes it from remaining groups, and dissolves groups below two members.
Read state, mute preferences, throttled message notifications, and message history
remain. Legacy system-message metadata stays in the schema solely to preserve old
messages; those messages render as plain text, without sold/rating controls.

## Notifications

`accounts.services` owns delivery. `NOTIFICATION_TYPES` lists each type with its `User` channel
field (`notify_connection_requests`, `notify_messages`: `in_app` / `email` / `both`) and whether
email goes out immediately. `notify()` creates the in-app row and/or queues the email, skipping
self-actions and blocked users. `queue_notification_email()` (only for `@bc.edu` addresses) saves
an `EmailLog` row and sends it with `transaction.on_commit`, so a rolled-back action sends nothing.
`deliver_email()` first claims the row with a conditional UPDATE (pending/failed → sending), so a
row is sent at most once even across overlapping runs; failures are recorded on the row
(`status`, `attempts`, `last_error`), logged to `turma.notifications`, and retried by
`retry_pending_emails()` up to 5 times. Rows stuck in "sending" for 10 minutes are retried.
Message emails come from `messaging.services.send_unread_message_emails()`: messages unread after
10 minutes, grouped by sender. Each chat is claimed by compare-and-set on
`ThreadState.last_emailed_at` in the same transaction that queues the email, so overlapping runs
never email the same messages. Muted chats are skipped. `manage.py send_notification_emails` runs
retries and message emails; schedule it every few minutes.
All reads go through `request.user.notifications`, so a student can only see, open or mark
their own. The shell's `unread_notifications` drives the bell count. To add RSVP notifications
when events return: add a channel field and migration, an entry in `NOTIFICATION_TYPES` and the
kind in `TYPE_FOR_KIND`, then call `notify()` for each organizer/club admin (skipping the RSVPer
when they own the event, which `notify()` already does for self-actions).

## Templates and shared UI

`base.html` provides mobile/desktop shells; CSS switches at 768px. Both layouts
exist in the DOM, so IDs use `m-` and `d-` prefixes. Inactive feed panels park their
content in `<template>` elements to avoid repeated post/comment IDs.

`templates/components/post.html` renders the common student post card with
`feed.services.PostCard` and the shell prefix. `post_comments.html`,
`post_comment.html`, `person_row.html`, and shared report/block/confirmation
components support the retained pages. Photo editing and academic combobox code
remain in `accounts/_scripts.html`.

The lazy `core.context_processors.Shell` supplies active navigation, notification
state, pending connections and the message dock. `core.http.done()` returns JSON
to fetch requests and redirects/messages to ordinary forms. Shared frontend
behavior lives in `static/js/turma.js`; feature-specific handlers were removed.
`turma.css`, `app-shell.css` and `editorial.css` style retained app pages;
`landing.css` and campus photos remain unchanged.

## Clubs

Clubs came back in Delivery 4 as a fresh app (see `clubs-feature.md`). Migration
`clubs/0003_clubs_return` creates new tables after `0002` dropped the old ones, so
no retired club data returns. Every role check lives in `clubs/services.py`; Events
can use `is_officer(user, club)` to decide who posts for a club.

## Analytics

Two read-only dashboards built on the other apps' data (no models of their own):

- **`/dashboard`**: what you went to (RSVPs to events that have started) and what you hosted
  (every event you posted, split into personal and club-posted). Filters: club, interest tag and
  one of your events. Picking a club adds "You and <club>": events it held, how many you went to
  or posted, and the share you went to.
- **`/clubs/<id>/insights`**, officers and the president only (404 otherwise): members over
  time, who the members are, event attendance, who comes (members vs. non-members, class years,
  interests) and "Where to branch out" (interests members and attendees have that no event in
  the period was tagged with). Filters: one event, a class year, an interest.

Both pages also carry timing and audience insights: when people RSVP (how far ahead), the
busiest / best weekday × time of day, streaks, returning guests, retention, engaged members,
new-member activation, interest match vs. discovery, average RSVPs per tag, events per officer
and club activity counts (announcements, chat; never content), membership and attendance by
class year, and RSVPs from connected vs. unconnected people (your connections on your
dashboard; for a club, non-members connected to anyone who has been a member). Helpers live in
`insights.py`.

Layers: `periods.py` (ranges, comparisons, chart buckets), `filters.py` (filter options),
`event_stats.py` / `user_stats.py` / `club_stats.py` (the numbers), `charts.py` (chart
geometry and number formatting), `templatetags/dashboard.py` + `templates/analytics/_*.html`
(stat, bar list, trend and range components). Charts are server-rendered (no chart library);
`static/js/analytics.js` only adds hover readouts and instant filter changes.

**Data kept for it.** Past events and their RSVPs are no longer deleted (only their flyers are,
30 days after the event; the Past lists and calendar still look back 30 days). Leaving a club
deletes the `Membership` row, so `clubs.MembershipSpell` keeps who was in a club when, written
by signals on `Membership`. A deleted account's spells keep their dates with no user, so past
headcounts stay right. History from before December 2026 only has what existed then: events
older than 30 days were already deleted and earlier departures were never recorded.

**Rules.**
- RSVPs stand in for attendance; there is no check-in. An event counts in the period its start
  falls in (Boston time), once it has started.
- Staff and the demo account are never counted; on your own dashboard, people blocked either
  way are left out of your guest counts.
- Class year is public. Interests count only for people who show them to everyone, majors
  likewise. No group under 3 people is shown by name (`club_stats.MIN_GROUP`). Breakdowns where
  one person has several values (interests, majors, tags) never sum the hidden ones into "Other".
- Club memberships are private, so club insights never break attendees down by their other clubs.

## Marketplace

`market` is a backend (see `marketplace-feature.md`): `Listing` and `ListingPhoto`, created by
`market/0003_listings_return` after `0002` dropped the old tables, so no retired listing data
returns. Every rule (validation, seller ownership, sold status, Browse filters) lives in
`market/services.py`. Pages return JSON until the frontend adds `templates/market/*.html`.

## Retired areas and schema history

Marketplace, events, the original clubs app, their actions/components/styles/demo photos and
backends have been removed, along with their calendar and global search pages.
Connections retains its people search. The landing page's original marketing
copy describes the wider intended product, rather than current feature status.

Events came back as a backend in `events/0003_event_framework` (new schema; the old tables stay
dropped), `clubs` is active again, and `market` came back as a backend in
`market/0003_listings_return`. Old migrations are unchanged, including the settings
and profile contributors' migrations. New forward migrations first materialize
club chat memberships, convert old thread kinds, detach notifications and student
posts, and only then drop retired tables. Generic ID functions referenced by old
migrations must remain importable in `core/ids.py`.

Upgrading intentionally removes retired feature rows. It preserves existing chat
participants/messages/read state, students, student-authored posts and their
comments/likes/media, connections, and retained preferences. Conversion does not
create new connections; historical chats still require the normal connections to
send new messages. Schema reversal alone cannot reconstruct deleted feature data;
restore a pre-upgrade database backup for a complete rollback.

## Verification

The suite covers retained flows, missing retired URLs, privacy and messaging
permissions, ownership-sensitive deletion, migration of old conversations/student
posts and the original vocabulary/program migrations using historical model
states. Migration tests use isolated Django test databases. `seed` contains only
optional retained-feature fixtures and must not be used to upgrade a database.

## Clock

`core.clock.now()` is the only source of "now". The real clock is the default (`DEMO_CLOCK=off`
in `.env`). With `DEMO_CLOCK=on` it is the demo clock: Fri Oct 17, 2025, 5:30pm ET, advancing
from server start. The test runner (`core/test_runner.py`) always switches the demo clock on, so
tests are deterministic. `seed` dates its data from the current clock (the demo start, or the
real time), so seeded events are always a mix of upcoming and recently past.
