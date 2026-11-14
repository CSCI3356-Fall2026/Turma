# Clubs Frontend & UI Documentation (Delivery 4, Role 1)

This document covers the frontend templates, UI flows, and photo upload functionality added for the Clubs feature.

---

## 1. Browser Demo & Testing

A local development login endpoint is provided to test all user roles without needing Google OAuth credentials:

1. **Start the local server:**
   ```bash
   ./.venv/bin/python manage.py runserver
   ```
2. **Access the dev login URL:**
   * **`http://localhost:8000/dev/login`**
   * Automatically signs in as demo student **Jordan D.** and opens `/clubs`.

### Demo User Roles (Jordan D.)
The database seed (`python manage.py seed`) sets up Jordan with three distinct club roles to showcase each tier of functionality:

- **President — Eagle Coders** (`/clubs/c_code`):
  - Badge `2` on the "Manage members" button indicates 2 pending join requests.
  - In `/clubs/c_code/manage`: approve or decline join requests, assign officer titles (e.g. "Treasurer"), demote officers, remove members, or transfer the presidency.
  - In `/clubs/c_code/edit`: upload/change the club profile photo (auto-submits and live-previews without page reload) or delete the club.
  - Post new announcements to the club feed.
- **Officer — BC Running Club** (`/clubs/c_run`):
  - Post announcements and edit club details.
  - Cannot remove fellow officers or hand over presidency.
  - Has the "Leave club" button with confirmation sheet/modal.
- **Member — Heights Film Society** (`/clubs/c_film`):
  - Views the full member roster and announcements feed.
  - Cannot post announcements or access manage tools.
  - Has the "Leave club" button with confirmation sheet/modal.
- **Non-member (Private) — Women in Computer Science** (`/clubs/c_wics`):
  - Shows "Ask to join" button.
  - Clicking sends a join request and toggles button to "Requested" (cancel on second tap).
- **Non-member (Open) — Saturday Service Corps** (`/clubs/c_service`):
  - Shows "Join" button.
  - Instantly joins the club without requiring approval.

---

## 2. Template Structure

All templates reside in `templates/clubs/` and extend `base.html`:

| Template | Purpose & Partials |
| :--- | :--- |
| `directory.html` | Dual-layout directory with desktop left rail ("Your clubs") and mobile tabbed view.<br>Includes `_filters.html` (search + category chips), `_list.html`, `_row.html`, and `_join.html`. |
| `detail.html` | Club overview page with two-column desktop layout.<br>Includes `_head.html` (avatar, metadata, CTAs), `_about.html` (description + meeting schedule), `_announcements.html` (timeline + officer composer), and `_people.html` (leadership + member roster). |
| `manage.html` | Officer-only management screen.<br>Includes `_manage.html` (pending requests + member list with title and role controls) and `_manage_confirms.html` (confirmation sheets/modals for removing members and transferring presidency). |
| `form.html` | Create club (`/clubs/new`) and edit club (`/clubs/<id>/edit`).<br>Includes `_fields.html` for club metadata and the dedicated photo upload card. |

---

## 3. UI Features & Details

### A. Navigation Shell Integration
- **Desktop Sidebar** (`templates/shell/snav.html`): Added active "Clubs" link with the Users icon.
- **Mobile Tab Bar** (`templates/shell/tabbar.html`): Added active "Clubs" tab.
- **Context Processor** (`core/context_processors.py`): Automatically sets active state when path starts with `/clubs`.

### B. Directory & Filter System
- **Search**: `GET /clubs?q=...` searches across club names and descriptions.
- **Category Chips**: Filter by `Academic`, `Social`, `Sports`, `Arts`, `Tech`, `Service`, `Other`. Selecting a category retains the current search query and vice versa.
- **Empty States**: Contextual empty states for no search matches, no clubs joined yet ("Your clubs"), and empty directory.

### C. Club Profile Picture Upload
- Added `photo` (`FileField` in `club_photos/`) and `photo_url` property to the `Club` model (`clubs/migrations/0004_club_photo.py`).
- **Endpoint**: `POST /clubs/<id>/photo` (officers only).
  - `action=upload`: Accepts JPG, PNG, GIF, WebP under 5 MB. Deletes old photo before saving new one.
  - `action=remove`: Clears photo and reverts club avatar to color/initials.
- **Interactive UI**: Located on `/clubs/<id>/edit`. Selecting a file auto-submits via AJAX and immediately updates the avatar preview in-place without losing form input state.

### D. Privacy & Role Safeguards
- **Roster Privacy**: Non-members only see "Who runs it" (president and officers); full member rosters are restricted to joined members.
- **Block Enforcement**: Members with mutual blocks are excluded from member lists on the server.
- **Presidency Protection**: Presidents cannot leave a club directly; they must hand over the presidency to another member first or delete the club.
