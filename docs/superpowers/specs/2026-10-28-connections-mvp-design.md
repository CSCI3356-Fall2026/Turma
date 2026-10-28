# Connections MVP design

## Intent and sources

A verified BC student can find another student, send a request, accept or decline it,
cancel an outgoing request, remove a connection, and message accepted connections.
The source requirements are `CSCI3356 Project Notes.docx`, Messages → Connections,
and `Delivery 2 Requirements Report.pdf`, Critical Requirements 4 and 7 (pages 1–2).
The source files remain local reference documents and are not committed.

## Approach

Extend the existing Django models, services, server-rendered templates and plain
JavaScript. Rebuilding the page in a frontend framework would duplicate working
behavior; a cosmetic-only pass would leave server permission gaps. Keep page reloads
after mutations so lists, search results, badges and counts agree with persisted state.
The user authorized implementing the updated MVP plan on a separate branch with
small commits. Work in the existing checkout on `feat/connections-mvp`.

## Required behavior

- Requests, Sent and Connected each show one list at a time on mobile and desktop.
- Received requests offer Accept and Decline; sent requests offer Cancel; connected
  rows offer Message and a confirmed Remove action. Search reflects the relationship.
- Only active BC student accounts are discoverable or eligible for new connections.
  Google OAuth remains the authority for verified accounts; do not invent a second
  verification system. Blocked users and the viewer are excluded.
- One connection per unordered pair, no self-connections. Repeated submissions and
  crossed requests must not create duplicates. Only the recipient can accept/decline;
  only the sender can cancel. Stale requests cannot be revived by acceptance.
- Declining is silent. Cancellation withdraws the request. Acceptance creates the
  existing notification and unlocks messaging and allowed connection-only fields.
- Pending requests never unlock messaging. Server checks protect thread creation
  and each send. Errors for blocked, missing or unconnected DM targets do not expose
  their account state. Group creation uses accepted connections only.
- Never-connected DM participants see a connection prompt instead of message content.
  After removal, an established conversation stays read-only. Reconnecting uses
  the same thread and history. Reconnection has an explicit Connect/Pending/Accept
  action so the read-only conversation has a way forward.
- Names use first name and last initial; discovery never displays student emails or
  restricted bio/major/interest data. Existing field visibility controls remain in
  force, including failing closed for unknown/private visibility values.
- Suggestions exclude self, blocks, pending and accepted connections. Reuse mutual
  friends and visible shared interests while clubs are retired. Offer suggestions
  on both layouts. Loading, empty, failure and retry states must be understandable.

## Boundaries and follow-ups

Full per-field Public / Connections-only / Fully private configuration and changing
new-profile defaults to Connections-only belong to the profile workstream. They
are promised by Requirement 4 but not fully supported by the current schema. This
branch must not expose a field with an unknown/private value, even after acceptance.
Class-year visibility and other profile fields remain a documented integration gap.
Club-based suggestions wait for clubs to return. Do not restore events, marketplace,
club chats, offline message queues or add group-member management. The three known
notification delivery/privacy gaps from PR #5 remain separate follow-up work.

## Completion

Request lifecycle, permissions, search, suggestions and reconnect behavior have
regression coverage. Focused and full tests pass, migrations are consistent, and
mobile/desktop behavior is exercised. Each deliverable has its own meaningful commit.
