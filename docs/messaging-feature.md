# Messaging feature (Delivery 3)

## Scope and behavior

This builds on the Connections MVP (see `connections-mvp.md`). Direct messages require an accepted connection. In groups, a student can send while
connected to at least one other member, provided there are no blocks between that student
and any member.
Marketplace "Message seller" reuses these chats (see below).

**One chat per pair.** Each direct chat stores a `dm_key` made from the two
student IDs in sorted order, and the database requires it to be unique. Opening a chat with
someone you already talk to reuses that chat. If two students start a chat with
each other at the same moment, the second request finds the first one's chat
instead of making a duplicate. Migration `0006_thread_dm_key` adds keys to existing
chats: the oldest chat for each pair gets the key, and any later duplicates keep
their messages untouched.

**Messages about a listing.** "Message seller" (`POST /market/<id>/message`) sends into the
pair's one direct chat; there is no separate marketplace chat. The message's `listing` field
(migration `0007_message_listing`) tags it, and the thread shows an "About: <title> · <price>"
card linking to the listing just above it, for both people. Deleting the listing keeps the
message and drops the card. `messaging.services.send(me, t, text, listing=...)` takes the tag;
every connection and block rule still applies.

**Live updates.** An open chat asks the server for newer messages every 4 seconds
(`GET /messages/<id>/poll?after=<last id>`). It stops while the browser tab is
hidden, and it waits longer after errors, up to 30 seconds. Each message carries
its ID on the page, so a message is never shown twice, including the one you just
sent. A message only counts as read if the chat is actually on screen. If the
connection is removed (or restored) while the chat is open, the page reloads into
the right state.

**Delivered / Read.** In direct chats, your latest message shows "Delivered" once
the server has saved it, and changes to "Read" when the other student opens the
chat. A new message goes back to "Delivered". Group chats don't show a status.

**Unread badge.** The Messages badge and the Home chat dot update live. They use
the poll inside a chat, and elsewhere they ask `GET /messages/unread` every 30 seconds.

**Leave group.** Use the chat menu (⋯), then Leave group, then confirm. The others
see "<name> left the group". If the creator leaves, the member who joined earliest
takes over, so deleting someone's account later doesn't remove the group for
everyone. If fewer than two people would be left, the group is removed. This matches
the account-deletion rules.

## Who can do what

| Situation | Read history | Send | Live updates |
| --- | --- | --- | --- |
| Connected, direct chat | Yes | Yes | Yes |
| Connection removed after chatting | Yes (read-only) | No: "Connect again to message" | Yes |
| Never connected | No | No | Nothing returned |
| Blocked either way in a direct chat | No (404) | No | 404 |
| Not in the chat / left the group | No (404) | No | 404 |
| Group chat | Yes | With at least one connection in the group and no blocks between the sender and any member | Yes |

Every check runs on the server. `send()` checks permission inside the same
database transaction that saves the message, so a connection removed or a block
added just before sending still stops it.

## Demo

1. Run `python manage.py migrate`, then `python manage.py seed` if the database is empty.
2. Sign in as two students in two different browsers, or one normal and one private
   window. They must be connected. Locally, `python manage.py create_demo_student`
   makes a student who accepts requests immediately.
3. Open the same chat in both and send a message. It appears on the other screen
   within about 4 seconds. Under your message it says "Delivered", then "Read" once they open the chat.
4. Remove the connection from one side. The other side's chat turns read-only on
   its own and keeps the history. Connect again and the message box comes back.
5. In a group chat, open ⋯ and choose Leave group.

## Limits

- Updates use polling, not websockets, so a message can take up to about 4 seconds to
  arrive. This keeps the Django setup simple, with no extra server.
- Delivered / Read is for direct chats only. Nobody can be added back to a group after leaving.

## Tests

`messaging/test_feature.py` covers each rule above. It includes a two-student
check where a second signed-in client polls for messages, and a migration test
for the key backfill. Run all tests with `python manage.py test`.
