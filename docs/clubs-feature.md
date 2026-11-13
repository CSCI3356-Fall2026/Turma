# Clubs (Delivery 4, Backend Clubs)

## What a student can do

| | Any student | Member | Officer | President |
| --- | --- | --- | --- | --- |
| Browse, search and filter clubs | Yes | Yes | Yes | Yes |
| Start a club (becomes its president) | Yes | Yes | Yes | Yes |
| Join an open club, or ask to join one that needs approval | Yes | | | |
| See who runs the club | Yes | Yes | Yes | Yes |
| See the full member list | | Yes | Yes | Yes |
| Leave | | Yes | Yes | Hand over first |
| Edit details, post and delete announcements | | | Yes | Yes |
| Approve or decline requests, remove members | | | Yes | Yes |
| Remove an officer, make officers, hand over the club, delete it | | | | Yes |

Every rule is in `clubs/services.py` and runs on the server. Pages only hide
buttons; a request sent anyway gets a clear error and changes nothing.

## Rules worth knowing

- **One president per club**, enforced by the database. The president can't leave
  until they hand the club to another member, who must already be in it. The old
  president stays on as an officer.
- **Names are unique**, ignoring capital letters and extra spaces.
- **Opening a club** (switching from "Officers approve" to "Anyone at BC") lets
  everyone who was waiting in.
- **Blocks:** the member list leaves out anyone with a block either way, like the
  rest of Turma.
- **Account deletion:** each club the student led passes to its longest-serving
  officer, else its longest-serving member. A club with nobody left is removed.

## Notifications

A new **Clubs** type in Settings (In-app by default) covers:

- members, when an officer posts an announcement;
- officers, when someone asks to join;
- the student, when their request is approved.

Declines are silent, the same as connection requests.

## Pages and URLs

| URL | What |
| --- | --- |
| `GET /clubs` | Directory: `?q=` search, `?category=`, `?tab=mine` |
| `GET, POST /clubs/new` | Start a club |
| `GET /clubs/<id>` | Club page |
| `GET, POST /clubs/<id>/edit` | Edit details (officers); delete (president) |
| `GET /clubs/<id>/manage` | Requests and member roles (officers) |
| `POST /clubs/<id>/join`, `/cancel`, `/leave`, `/delete` | Membership and deleting |
| `POST /clubs/<id>/requests/<rid>/approve`, `/decline` | Answer a request |
| `POST /clubs/<id>/members/<uid>/role`, `/remove`, `/president` | Officer tools |
| `POST /clubs/<id>/announcements`, `/announcements/<aid>/delete` | Announcements |

Posts follow the rest of the app: `fetch()` gets JSON, plain forms get a redirect
and a toast.

## For the other roles

- **Events (role 4):** link events to `clubs.Club` and check `clubs.services.is_officer`
  before letting someone post for a club.
- **Integration (role 5):** `clubs.services.my_clubs(user)` gives a student's clubs
  for a profile tab, and `members(viewer, club)` gives the member list. Club group
  chats aren't linked yet.
- **Frontend Clubs (role 1):** templates are in `templates/clubs/`, and styles are
  under "Clubs" at the end of `static/css/app-shell.css`.

## Demo

After pulling, run `python manage.py migrate`. `python manage.py seed` (which
resets demo data) adds six clubs. Jordan, the demo student, is the president of
Eagle Coders (two requests waiting), an officer of BC Running Club and a member of
Heights Film Society, so every role can be shown from one account.

## Tests

`clubs/tests.py` covers the rules and `clubs/test_pages.py` covers the pages and
actions. Run them with `python manage.py test clubs`.
