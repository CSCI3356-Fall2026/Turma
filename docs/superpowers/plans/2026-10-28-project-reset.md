# Project Reset Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans for runtime integration, with bounded parallel template, migration and test tasks recorded in the implementation record. Track steps below and verification in docs/RESET-ASSESSMENT.md.

**Goal:** Deliver the approved reduced Turma feature set in a clean PR preserving existing history.
**Architecture:** Merge the profile branch (including settings), remove active retired apps, and detach retained features with forward schema/data migrations. Historical migration packages remain installed solely to support existing databases.
**Tech Stack:** Django 5.2, SQLite, server templates and plain JavaScript.
**Spec:** docs/superpowers/specs/2026-10-28-project-reset-design.md

## Global Constraints

Preserve commit history and other branches. Retain landing/OAuth/onboarding/home feed/messages/profile/settings. Preserve old conversations before removing feature foreign keys. Do not migrate an existing user database. Keep dependencies unchanged unless required for execution.

## Review Focus

Existing club membership must be materialized into chat participants before dropping tables. Old account-deletion behavior must still remove owned groups and DMs. Fresh and upgraded schemas must agree. Anonymous and onboarding gates must not turn removed URLs into working features. Navigation and templates must have no dangling feature actions.

### Task 1: Integrate collaborators and establish baseline

Files: existing profile/settings branch changes; this plan and spec.
- [x] Create isolated cleanup branch/workspace and merge origin/profile-update without rewriting its commits.
- [x] Install dependencies in a temporary virtualenv and run the integrated test suite; record baseline.

### Task 2: Detach homepage, accounts, and messaging

Files: feed/{models,services,views,tests}.py; accounts/{models,services,views,tests}.py; messaging/{models,services,views,tests}.py; related templates; core helpers/seed/tests; turma/{urls,test_rules}.py.
- [x] Write regression tests for student feed actions/tabs/filters, onboarding without clubs, retained profile/settings/group deletion, ordinary messaging, and missing retired routes. Run to establish expected failures.
- [x] Adapt existing code at the owning layer, preserving OAuth/logout and collaborator profile/settings behavior. Remove discarded templates/actions/components/navigation; update retained tests and seed fixtures.
- [x] Run retained tests and fix regressions.

### Task 3: Forward migrations and feature removal

Files: accounts/feed/messaging new migrations; clubs/events/market migration-only packages; core/test_reset_migrations.py.
- [x] Write migration regression test creating old feature-linked threads, messages, read state and posts; migrate forward and assert conversation/student-post survival and removal of retired tables.
- [x] Add data migration materializing club members and converting legacy thread kinds before removing relationships; generate field/table retirement migrations with explicit dependency ordering.
- [x] Remove retired implementation files and feature-only assets; retain historical migrations/helpers needed to load them.
- [x] Run migration test, makemigrations --check --dry-run, Django checks and full retained suite.

### Task 4: Document, review and open PR

Files: README.md, docs/ARCHITECTURE.md, docs/RESET-ASSESSMENT.md.
- [x] Document new scope/setup, migration caveats, preservation of collaborators and validation evidence.
- [x] Review the complete diff with a fresh reviewer; fix material findings and verify.
- [x] Commit the tested cleanup in a small set of commits; push only the new branch and create PR against main. Do not merge.
