# Clubs (Delivery 4, Backend Clubs)

This branch is the **backend only**: models, rules, URLs, notifications and demo
data. The screens belong to Frontend Clubs (role 1). Until their templates exist,
each page URL returns its data as JSON, so everything can be used and tested now.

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

Every rule is in `clubs/services.py` and runs on the server. A request that breaks
a rule gets a clear error and changes nothing, so the pages only need to hide
buttons for convenience.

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

| URL | Template | Data the page gets |
| --- | --- | --- |
| `GET /clubs` | `clubs/directory.html` | `rows`, `mine` (lists of Row: `club`, `role`, `requested`), `q`, `category`, `categories`, `tab`, `filtered`. `?q=` searches, `?category=` filters, `?tab=mine` lists my clubs |
| `GET /clubs/<id>` | `clubs/detail.html` | `club` (with `member_count`), `r` (my Row), `me_officer`, `waiting`, `leaders`, `people` (members only), `announcements`, `announcement_max` |
| `GET /clubs/<id>/manage` | `clubs/manage.html` | Officers only. `club`, `requests`, `people`, `me_president`, `title_max` |
| `GET, POST /clubs/new` and `/clubs/<id>/edit` | `clubs/form.html` | `club` (None when new), `v` (values), `error`, `categories`, `limits`, `is_president`. POST fields: `name`, `category`, `description`, `meets`, `privacy` (`open` or `request`) |

**How the frontend hooks in:** add a template at the path above and the URL renders
it with that data straight away. No backend change is needed. Until then, or with
`?format=json`, the URL returns the same data as JSON. The docstring of each view
in `clubs/views.py` lists exactly what it passes.

Actions (all POST, `fetch()` gets JSON and plain forms get a redirect with a toast):

| URL | Who | Does |
| --- | --- | --- |
| `/clubs/<id>/join` | Not a member | Joins, or sends a request. JSON `state` is `joined` or `requested` |
| `/clubs/<id>/cancel` | Requested | Takes the request back |
| `/clubs/<id>/leave` | Member or officer | Leaves |
| `/clubs/<id>/delete` | President | Deletes the club |
| `/clubs/<id>/requests/<rid>/approve`, `/decline` | Officer | Answers a request |
| `/clubs/<id>/members/<uid>/remove` | Officer | Removes a member (president: officers too) |
| `/clubs/<id>/members/<uid>/role` | President | `role` = `officer` (with optional `title`) or `member` |
| `/clubs/<id>/members/<uid>/president` | President | Hands the club over |
| `/clubs/<id>/announcements` | Officer | Posts `text` (up to 1000 characters) |
| `/clubs/<id>/announcements/<aid>/delete` | Officer | Deletes one |

A refused action answers 400 with an `error` message ready to show the student.

## For the other roles

- **Events (role 4):** link events to `clubs.Club` and check `clubs.services.is_officer`
  before letting someone post for a club.
- **Integration (role 5):** `clubs.services.my_clubs(user)` gives a student's clubs
  for a profile tab, and `members(viewer, club)` gives the member list. Club group
  chats aren't linked yet.
- **Frontend Clubs (role 1):** build the four templates above and turn on the
  Clubs button in `templates/shell/tabbar.html` and `snav.html`, which are still
  placeholders. A rough draft of the screens is on the `club-frontend-draft` branch
  if it helps; it's yours to use or ignore.

## Demo

After pulling, run `python manage.py migrate`. `python manage.py seed` (which
resets demo data) adds six clubs. Jordan, the demo student, is the president of
Eagle Coders (two requests waiting), an officer of BC Running Club and a member of
Heights Film Society, so every role can be shown from one account.

## Tests

`clubs/tests.py` covers the rules and `clubs/test_pages.py` covers the pages and
actions. Run them with `python manage.py test clubs`.
