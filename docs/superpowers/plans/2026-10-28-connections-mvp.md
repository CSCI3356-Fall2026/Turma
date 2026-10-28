# Connections MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete the existing friending flow with reliable permissions, discovery,
request state and messaging integration.

**Architecture:** Reuse `accounts.services` for relationships and privacy,
`messaging.services` for messaging permissions, and existing Django templates and
AJAX form handling. Mutations reload the page; search remains a small plain-JS enhancement.

**Tech Stack:** Django 5.2, SQLite, Django TestCase, HTML/CSS, plain JavaScript.

**Spec:** `docs/superpowers/specs/2026-10-28-connections-mvp-design.md`

## Global Constraints

- Work on `feat/connections-mvp`, starting at merged main `ac3c797`.
- No new runtime dependencies, no frontend framework, no source-document commits.
- Keep server checks authoritative and existing form fallbacks working.
- Preserve notifications through existing hooks; do not fix PR #5's email pipeline here.
- Broad profile privacy configuration and retired feature integration remain explicit follow-ups.

## Review Focus

- Simultaneous/crossed requests must not create two relationships for one pair.
- A stale accept after cancel/block must not recreate a deleted request or notify.
- Search failures and stale responses must not leave misleading results/actions visible.
- Hidden student data must not appear in search or suggestion explanations.
- Removal/reconnection must preserve history while preventing pending-request sends.

## Task 1: Enforce request lifecycle invariants

**Files:** `accounts/models.py`, new accounts migration, `accounts/services.py`,
`accounts/actions.py`, new `accounts/test_connections.py`.
**Interfaces:** Preserve `request_connection(me, other, note='') -> Connection` and
`accept_connection(me, connection) -> None`; make database state authoritative.

- [x] Add tests for reversed duplicate pairs, self-pairs, repeated sends, crossed
  requests, stale acceptance after cancellation/block and unauthorized mutations.
- [x] Run `python manage.py test accounts.test_connections` and confirm new gaps fail.
- [x] Add unordered-pair uniqueness and a self-pair check, with migration cleanup
  preserving an accepted relationship over a pending duplicate. Use atomic conditional
  mutations so stale request objects cannot resurrect removed rows.
- [x] Run focused request and existing account/messaging tests; inspect migration drift.
- [x] Commit: `fix(connections): enforce request lifecycle invariants`.

## Task 2: Restrict discovery and preserve privacy

**Files:** `accounts/services.py`, `messaging/views.py`, `accounts/test_connections.py`.
**Interfaces:** Keep `visible_users(me) -> QuerySet[User]`, `suggest_people(...)` and
`reason_line(me, other) -> str`; use a shared active-BC-student eligibility predicate.

- [x] Test search/suggestions exclude inactive, staff, non-BC, blocked and self accounts;
  direct connection requests reject ineligible targets; private/unknown visibility
  stays hidden after acceptance and does not leak through suggestion explanations.
- [x] Run focused tests and confirm failures identify the missing guards.
- [x] Filter discovery consistently, validate request eligibility and fail closed in
  `_visible`; preserve existing valid public/connection settings and OAuth verification.
- [x] Run account, messaging and feed tests.
- [x] Commit: `fix(connections): restrict discovery and protect private details`.

## Task 3: Complete page actions and responsive discovery

**Files:** `templates/messaging/connections.html`, connection row partials,
`templates/components/person_row.html`, `static/js/connections.js`, `messaging/tests.py`,
new JavaScript behavior tests if a runnable Node harness is available.
**Interfaces:** Reuse `data-ajax`, `data-reload`, confirmation overlays and the existing
`/connections?q=...` JSON fragment response; preserve `?tab=requests|sent|connected`.

- [x] Add rendered-page tests for both tab sets, one selected panel per layout,
  suggestions on desktop/mobile and enhanced action forms; exercise search loading,
  failure/retry, stale responses and clearing search with a browser or JS harness.
- [x] Run new tests before implementation and observe expected failures.
- [x] Use consistent tabs; enable existing AJAX feedback/reloads on row actions;
  expose suggestions on both layouts; extract search code with visible loading/error
  states, retry, response validation and stale-request suppression.
- [x] Verify focused tests and meaningful browser/JS interactions.
- [x] Commit: `feat(connections): complete responsive tabs and search feedback`.

## Task 4: Complete messaging and reconnection integration

**Files:** `messaging/services.py`, `messaging/views.py`, thread templates,
new reconnect partial, `messaging/tests.py`.
**Interfaces:** Preserve `dm_with(me, other) -> Thread`, `start_chat(...) -> Thread`
and `can_send(me, thread) -> tuple[bool, str]`; reconnect must reuse existing DM IDs.

- [x] Test never-connected/pending thread views hide history, removal retains read-only
  history for both users, reconnect exposes the correct action, and acceptance reuses
  the same thread. Test blocked/missing/unconnected DM creation errors are equivalent.
- [x] Run focused tests and inspect expected failures.
- [x] Protect DM creation against blocks/ineligible targets, gate never-connected
  thread content, and add relationship-aware reconnect actions without enabling sends.
- [x] Run all messaging and lifecycle integration tests.
- [x] Commit: `fix(connections): enforce messaging gates and support reconnecting`.

## Task 5: Final proof and handoff

**Files:** This plan and new `docs/connections-mvp.md`.
**Interfaces:** Deliver a reviewable branch with small commits, not a merge or deployment.

- [x] Exercise two-user send/accept/message/remove/reconnect plus cancel, decline,
  blocked actions and persisted refresh state. Verify both rendered layouts and JS state; attempt visual QA and record permission limitations.
- [x] Run the full Django suite, `makemigrations --check --dry-run`, and JS tests/checks.
- [x] Review the whole diff; fix any introduced defects with focused regression proof.
- [x] Record results and the exact remaining profile/club/notification gaps.
- [x] Commit: `docs(connections): record MVP verification and follow-ups`.

## Execution record

- Baseline: 180 Django tests pass on `ac3c797` (2026-10-28).
- Executor: inline, as requested; each task gets focused verification and a commit.
- Local Python runtime: `/private/tmp/turma-pr5.3XDeGi/.venv/bin/python` (installed
  project requirements from the earlier PR review; not a new repo dependency).

- Task 1: `a5430da` — request invariants; 191 Django tests passed.
- Task 2: `9fb4194` — discovery/privacy; 196 Django tests passed.
- Task 3: `98ebd46` — responsive tabs/search; 198 Django and 6 JS tests passed.
- Task 4: `562a8b2` — messaging/reconnect; 205 Django tests passed.
- Review fixes: `c138e91` — SQLite request/acceptance concurrency and hidden-field
  recommendation inference; regression tests observed failing before fixes.
- Final verification: 207 Django tests and 7 JS tests pass; migration check reports
  no changes; JS syntax and whitespace checks pass. Live localhost page/search
  return HTTP 200. Browser visual QA was blocked by Computer Use permissions.
- Final handoff: `docs/connections-mvp.md` records rollout, manual demo, review
  decisions and remaining adjacent-feature requirements. Keep this branch local.
