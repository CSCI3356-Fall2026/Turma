# Turma project reset

## Intent and scope

Return unfinished product areas to the team without discarding collaborators'
work or rewriting shared history. Deliver a pull request targeting `main`.

Keep landing, BC Google OAuth login/logout, onboarding, the authenticated
homepage, messaging/connections, profiles, and settings. Integrate
`origin/profile-update` with its original commits; that branch already contains
Jack's settings commit from `origin/settings-update`. Preserve unrelated branches.

Delete the active marketplace, events, and clubs implementations: models used at
runtime, services, actions, routes, page templates, feature-only components,
feature-specific seed data, and unused assets. Also remove calendar and search
functionality tied to those discarded features. Retain shared helpers/assets
required by the supported pages.

## Homepage and onboarding boundary

Preserve the existing responsive homepage shell, student post creation, links,
interest tags/filtering, likes, comments, and feed tabs. Keep Devan's full academic
program names and updated interest vocabulary. Implement student-based suggestions
where the previous suggestions depended on clubs, using the existing interests.
Remove event cards/RSVPs, marketplace recommendations, club follows/tags/posting,
event creation from posts, seasonal links into discarded pages, and their controls.
Those interactions cannot remain functional after their backing features are
removed. Navigation must link only to retained routes.

Onboarding retains photos, academic programs, interests, and people/connections;
remove its club-recommendation step and update progression accordingly.

## Messaging, profiles, and settings

Keep direct and group messaging, connection permissions, read/unread state,
blocking, and notification preferences applicable to retained features. Remove
marketplace/club chat creation and context. Preserve existing messages: convert
marketplace conversations to direct chats and club conversations to group chats,
retaining participants (including existing club-chat members), messages, and read
state before removing feature relationships. Preserve Jack's deletion/ownership
behavior and Devan's profile name, photo, academic program, interest, privacy,
and editing improvements, adapting references where removed features require it.
No other contributor's commits will be rewritten or dropped. Any necessary
adaptation of their changes must be documented explicitly in the PR.

## Database compatibility

Use forward migrations rather than modifying previously applied migrations.
If deleting app packages would break the historical migration graph, keep only
minimal migration packages/app registrations for those retired apps, with no
active feature implementation. Add migrations to remove cross-app references
and retired tables in dependency order. Verify both clean database creation and
upgrade from the existing schema. Do not run destructive migrations against any
existing user database as part of this work.

## Approaches

1. **Forward cleanup PR (selected by the user):** integrate collaborators' existing
   commits, then remove discarded functionality in a small set of new commits.
   Preserves shared history and makes review/recovery straightforward.
2. **Rewrite historical commits:** would also change IDs of descendant commits
   from other contributors and require shared-history replacement. Rejected by
   the user in favor of preserving history.
3. **Disable routes only:** easy, but leaves the completed feature implementations
   in the codebase. Does not meet the requested fresh start.

## Verification and documentation

Establish the integrated-branch test baseline before deleting code. Add focused
regression coverage for the retained homepage, onboarding progression,
messages/profile/settings, and absence of discarded routes. Run Django checks,
migration consistency checks, migration upgrade/clean-install checks, and the
retained test suite. Document retained features, retired code, migration-only
packages, collaborator integration, and local setup in the README and architecture
documentation. Create the PR after verification; leave merging to the user.
