# Connections MVP handoff

## Scope and behavior

This work completes the existing Connections page for friending BC students.
It follows the Messages → Connections section of **CSCI3356 Project Notes** and
Critical Requirements 4 and 7, pages 1–2, of **Delivery 2 Requirements Report**.

Requests, Sent and Connected show one list at a time on both responsive layouts.
Incoming requests offer Accept/Decline, outgoing requests offer Cancel, and accepted
connections offer Message/Remove. Removal requires confirmation. Search uses the
same relationship-aware actions. Successful mutations reload persisted state so
lists, badges and counts agree; failures use the existing feedback and retry controls.
Search shows loading/error states, ignores stale responses, and synchronizes layouts.

Discovery excludes self, blocked, inactive, staff and non-BC accounts. Suggestions
exclude pending and accepted relationships and reuse mutual friends and interests.
They use only visible interests/majors for matching and ranking, and appear under
Sent on both layouts. Google sign-in remains responsible for
verifying BC addresses. Search and suggestions do not render student emails or
restricted profile fields; unknown/private visibility values fail closed.

For local demos, `python manage.py create_demo_student` creates an idempotent,
labeled BC demo profile. With `DEBUG=1`, it is prioritized under Suggestions and
connection requests to it are accepted immediately, unlocking the regular DM flow.
The command refuses to run with `DEBUG=0`; production requests to a marked profile
still follow the ordinary pending/accept process.

Requests are unique per unordered student pair. Self-connections are prohibited.
Repeated sends reuse the pending request; requesting someone who already requested
you accepts the existing request. Stale acceptance cannot revive or re-notify a
deleted/already-accepted request. Declining is silent; cancellation withdraws a request.

Only accepted connections unlock new chats and sending. Server checks also reject
blocked and inactive accounts. Missing, blocked and unconnected DM targets produce
the same error. New-chat group selection is limited to accepted connections.
Never-established DMs hide their contents and do not mark messages read. Removing
an established connection preserves read-only history for both students. The thread
offers Connect, Pending/Cancel, or Accept according to the current relationship;
acceptance reopens the same conversation and preserves its history.

## Migrations and rollout

Run `python manage.py migrate` before serving the new code. Deploy code and schema
together; mixed old/new workers are not supported by this MVP's SQLite deployment.

- `accounts.0008_connection_invariants`: deduplicates historical reversed pairs,
  retaining an accepted row over a pending row (oldest within a status), removes
  invalid self-pairs, and adds unordered uniqueness and a self-pair check. Valid
  relationship IDs, status, notes and timestamps are preserved. Rolling back restores
  the former directional uniqueness but does not recreate invalid duplicate/self rows.
  Take a database backup first if exact restoration of invalid historical rows matters.
- `messaging.0005_thread_connection_established`: records whether a DM was established
  between accepted connections. Existing DMs retain history, including already-removed
  connections, and new DMs are marked by the messaging service. Rollback drops this
  marker without deleting threads or messages.
- `accounts.0009_user_is_demo`: adds an opt-in demo marker, false for existing students.

## Verification

- Baseline: 180 Django tests passed before changes.
- After Connections MVP implementation: 207 Django tests pass, including new migration upgrade/rollback
  checks and two-client request/accept/message/remove/reconnect integration tests.
- After the local demo student addition: 213 Django tests pass, including six tests for
  demo prioritization, immediate acceptance, messaging access, command idempotency and
  keeping demo behavior disabled outside `DEBUG`.
- The suite includes a file-backed SQLite probe with four synchronized two-thread
  cases: independent requests, repeated requests, crossed requests and independent
  acceptance. These reproduce SQLite locking behavior missed by shared-memory tests.
- Seven executable Node tests cover search loading, success, network retry, invalid
  responses, stale responses, clearing search and responsive tab synchronization.
- `python manage.py makemigrations --check --dry-run`: no changes detected.
- JavaScript syntax checks and `git diff --check` pass.
- A localhost preview using a disposable database returned HTTP 200 for Connections
  and AJAX student search; the response includes both tab sets and suggestion sections.
- Visual browser inspection could not run because Computer Use permissions were not
  granted. Rendered HTML and JS state transitions are tested; visual QA remains manual.

Commands (use a Python environment with `requirements.txt` installed):

```sh
python manage.py test
python manage.py makemigrations --check --dry-run
node --test tests/js/connections.test.cjs
node --check static/js/connections.js
git diff --check
```

## Manual demo checklist

Use two verified test accounts and check narrow/mobile and wide/desktop viewports:

1. A searches for B and selects Connect. Refresh: A sees Sent; B sees Requests.
2. B accepts. Both see Connected and a Message action; allowed connection-only profile
   fields become visible. A and B open the same DM and exchange a message.
3. A removes B using the confirmation dialog. Both retain history and cannot send.
4. A reconnects. A sees Pending/Cancel; B sees Accept; sending stays disabled until
   B accepts. Acceptance reopens the original thread.
5. Repeat using Cancel and Decline. Decline sends no notification to the requester.
6. Block a student: they disappear from discovery and cannot message or connect.
7. Search on each layout, try an unmatched name, and test a network failure/retry.
   Resize after selecting a tab/searching; the other layout retains the selection.

## Remaining work owned by adjacent features

- **Profile privacy:** the report promises Public / Connections-only / Fully private
  for individual profile fields and Connections-only defaults. The retained schema
  still exposes only Everyone / Connections-only controls for bio/interests and
  major/minor, with public defaults. This branch fails closed for private/unknown
  values but does not add those broader controls or alter existing preferences.
  Class-year visibility remains a profile-owner concern.
- **Club suggestions:** restore mutual-club discovery when clubs return. Do not
  reinstate retired clubs/events/marketplace as part of the Connections MVP.
- **Notifications (PR #5):** sanitize old message notification snippets; prevent
  duplicate scheduled emails during overlapping runs; persist/retry failed immediate
  emails. These known gaps remain unchanged by this branch.
- **Future integrations:** group member-add APIs and offline delivery must apply the
  same server permission checks when those features are introduced.
- **Concurrency beyond connections:** the final review identified existing simultaneous
  DM-creation/send race windows as separate messaging work. This branch addresses
  request/acceptance concurrency and does not claim to eliminate those older windows.

## Review decisions

The independent whole-branch review found two issues: SQLite transaction lock upgrades
and hidden fields influencing suggestion ranking. Both have regression tests observed
failing before their fixes and passing afterward, with the full suite green.

The implementation keeps the user's separate branch in the existing checkout, preserves
existing DM history during backfill, and leaves adjacent profile/club/notification work
with its owners. An invalid historical DM could retain read-only visibility for its
existing participants; the backfill follows the prior connections-only creation service.
Visual QA remains manual because browser permissions were unavailable. No minor review
findings were deferred.
