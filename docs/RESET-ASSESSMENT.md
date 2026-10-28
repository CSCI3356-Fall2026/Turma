# Project reset implementation record

Date: 2026-10-28. Base: `origin/main` at `c54ae0d`.
Branch: `cleanup/project-reset`. No existing commits were rewritten, no original
branch was deleted, and main was not changed directly. Remote branch heads were
verified before implementation.

## Approved boundary

Keep landing, BC Google OAuth login/logout, onboarding, homepage student feed,
messages/connections, profiles and settings. Remove active events, clubs,
marketplace, their connected code/widgets, calendar and global search. Keep the
original landing page and photos. Existing history stays intact; deliver a PR.

## Contributor preservation

The requested SHRESTS-hub work appears in Git as
`sshrestha0177 <shrests@bc.edu>`. Their scaffold/shared code remains wherever
required by the approved retained features. The cleanup targets feature scope,
not a blanket revert of everything by that author.

`origin/profile-update` was merged into the cleanup branch with original commits:

- Jack: `8d4ecb5` — settings/privacy and account deletion.
- Devan: `8f4865b` — profile identity inherited from Google login.
- Devan: `920c5a0` — expanded academic/interest vocabulary.
- Devan: `26af21c` — profile and photo editing.

That branch already contains Jack's settings commit; a second merge of
`settings-update` was unnecessary. Existing main contributions `2ba9abf` (BC
Google access/configuration/privacy documentation) and `5825f46` (logout menus)
remain. Other contributors' historical branches, including `django-version`, are
unchanged. No force push is used.

Necessary adaptations to collaborators' feature-adjacent code:

- Preserve profile/photo editing, immutable login-derived names, full program
  names, interest choices and validation, privacy, and their regression tests.
- Move Devan's academic interest hints from `clubs/services.py` to
  `core/programs.py`; keep his vocabulary/program migrations unchanged.
- Preserve Jack's group ownership and deletion rules; remove only deletion paths
  for retired club/listing/event data.
- Remove discarded-feature sections from profile, preferences, onboarding, and
  homepage. Update mixed regression tests to exercise the retained behavior.
- Exercise the original interest migration against historical User/Club/Post
  model states, since Club is no longer an active runtime model.

## Navigation placeholders

Follow-up: Calendar, Events, Market and Clubs remain visible as disabled desktop
navigation buttons. Mobile restores the original Home / Events / Create / Market /
Clubs layout. Disabled items have no destination or action; their pages and
backends remain removed. Messages, connections, profiles and settings remain
accessible through the retained navigation, header and account controls.

## Removed and retained implementation

Deleted runtime models/services/views/actions/routes/tests for marketplace,
events and clubs; their page templates and feature-only components; calendar and
global search; old cross-feature seed data/photos and CSS/JavaScript handlers.

Home keeps its responsive shell, composer, student posts/links/tags, likes,
comments, session interest filters and All/Friends/Suggested tabs. Suggestions
now use student interest tags. Event creation, RSVP/follow actions, club-authored
posts, listings and their homepage/profile sections are removed.

Onboarding is now login → year/major/photo → interests → people → Home.
Messaging keeps direct and group conversations, read state, muting, connection
permissions, blocking and notifications. Connections keeps its people search.

## Database upgrade and rollback

Keep only `__init__.py`, `apps.py`, and historical/retirement migrations in the
three retired app packages. These migration-only registrations are required by
existing migrations. Their final migration state has no models or tables.

Forward migrations run in dependency order:

1. Preserve explicit chat participants; materialize memberships for old club group
   chats (not club inquiries); convert club threads to groups and marketplace
   threads to direct chats. Preserve names/creators/messages/read and mute state.
2. Preserve retained message notifications, rewrite their links, detach feature
   references, and remove obsolete notifications/preferences/statistics.
3. Detach student posts from removed features, preserving comments/likes/media;
   discard posts with no student author (club-only posts).
4. Drop retired event, marketplace and club tables.

Historical message system/rating metadata remains so old messages retain their
content; no active marketplace rating/sold UI remains. Conversion does not create
new connections: sending still follows the existing connections policy.

**Before upgrading an existing database, back it up with its uploads.** Retired
feature rows and their metadata are intentionally dropped. Reversing migration
schema cannot recover those rows or original chat kinds; restore the backup for
full rollback. No pre-existing user database was migrated during development.
All upgrade and clean-install checks used isolated test/temporary databases.

## Validation

- Integrated branch baseline: 269 tests passed before removal.
- New reset regression tests first failed on retired routes, widgets and club
  onboarding; passed after implementation.
- Full retained suite: 149 tests passed, including legacy-schema upgrade and clean
  database migrations, OAuth, onboarding, feed, messaging, profile/settings,
  privacy, account deletion, program and historical vocabulary coverage.
- Django system check: no issues. `makemigrations --check --dry-run`: no changes.
- All 93 remaining templates compile and their literal includes resolve;
  JavaScript syntax and Git whitespace checks pass.
- A fresh independent review found no important issues. Its active-navigation
  styling/accessibility finding was fixed before final verification.
- Local HTTP smoke checks returned 200 for Home, profile/edit, settings/privacy,
  messaging and connections; all eight rendered inline scripts passed syntax checks.
- Browser automation was unavailable in this session. Server-rendered pages and
  mutations were checked by Django's integration client; no live Google account
  was used for automated sign-in (only the external Google calls are mocked).

## Execution notes

Implementation used bounded parallel work for templates, migration preservation,
and retained test adaptation, with runtime integration and review handled
centrally. This replaced the initial inline-only plan to keep file ownership
separate while completing the approved scope. Minimal migration packages and
legacy message metadata are deliberate compatibility exceptions to code removal.
