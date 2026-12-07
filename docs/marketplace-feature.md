# Marketplace (Delivery 5)

Listings: posting, editing, photos, Browse with search and filters, saving, messaging the seller,
and sold status. The backend is described below; the frontend has its own section,
[Frontend](#frontend), just before Tests.

Every page renders its template (`templates/market/browse.html` and so on). Add `?format=json`
to any page to get the same data as JSON.
Add `?format=json` to any page to always get JSON.

## Who can do what

| Action | Any signed-in student | The seller |
|---|:-:|:-:|
| Browse, search, filter, sort | ✅ | ✅ (their own listings are left out of Browse) |
| Open a listing (sold ones too) | ✅ (404 if there's a block with the seller) | ✅ |
| Post a listing | ✅ | ✅ |
| See their own listings (`/market/mine`) | ✅ | ✅ |
| Open or save the edit form | ❌ (404) | ✅ |
| Delete, mark sold, relist | ❌ ("Only the seller can do that.") | ✅ |
| Add or remove photos | ❌ | ✅ |
| See who bought it (`sold_to`) | ❌ | ✅ |
| Message the seller about a listing | ✅ (available ones; asks to connect first if needed) | ❌ ("That’s your listing.") |
| Save a listing to come back to | ✅ (available ones; not after a block) | ❌ ("You can’t save your own listing.") |

All of these checks are in `market/services.py`. Templates and JavaScript never decide them.

## Rules

- **Title:** required, up to 60 characters. **Description:** required, up to 1,000.
- **Price:** required. `0` means **Free**. Never negative, up to $10,000, at most 2 decimals. `$`
  and commas are accepted (`"$1,200"`). An optional **price note** (`price_suffix`, e.g. "for 2")
  can be up to 20 characters.
- **Category:** Textbooks, Furniture, Bikes, Tickets, Electronics, Other.
- **Meetup spot:** required, one of `core.constants.SAFE_SPOTS`: the campus spots (`CAMPUS_SPOTS`,
  "O’Neill Library lobby" first, the form's default) and every dorm lobby (`DORM_LOBBIES`, like
  "Vanderslice Hall lobby"). The form shows the campus spots as choices plus "A dorm lobby", where
  you type your hall and pick it from the suggestions (sent as `meetup_spot_dorm`).
- **Photos:** 1 to 6 per listing. Each is a JPG, PNG, GIF or WebP image of 4 MB or less (SVG is
  refused). The first photo (`order` 0) is the cover. A listing can't lose its last photo.
- **Sold:** the seller marks it sold with an optional buyer (a student), or with none for "Someone
  not on Turma". Sold listings leave Browse but stay viewable and stay on profiles. **Relist**
  undoes it.
- **Blocks:** listings from someone you blocked, or who blocked you, never show up anywhere for you.

The database also refuses negative prices, unknown categories or statuses, sold fields that
don't match the status, and a seller as their own buyer.

## Item checker (what can't be sold)

`market/moderation.py` checks every listing's **title, description and price note** before it's
saved, when it's posted and when it's edited. A listing for something that isn't allowed is
refused, so nothing is stored and no photo is uploaded.

| Not allowed | Examples it catches |
|---|---|
| Weapons and ammunition | gun, rifle, Glock, ammo, taser, brass knuckles |
| Drugs, drug gear and prescription medicine | weed, edibles, Adderall, Xanax, bong |
| Alcohol, tobacco and vapes | beer, vodka, JUUL, vape, cigarettes |
| Fake IDs and counterfeit goods | fake ID, counterfeit, knockoff |
| Exam answers and paid schoolwork | exam answers, test bank, "I'll write your essay" |
| Adult content and services | porn, sex toy, escort |
| Stolen items | stolen |
| Offensive language | profanity |

- **Tricks are caught:** capitals and accents, number-for-letter swaps (`w33d`), and spaced-out
  letters (`w e e d`, `w.e.e.d`).
- **Normal items pass:** phrases like "glue gun", "Nerf gun", "wine glasses", "weed whacker" and
  "root beer" are allowed. Words match whole, so "gun" doesn't flag "begun".
- **The error names the field**, like the other form errors: `{"field": "title", "error":
  "Weapons and ammunition aren’t allowed on the Turma Marketplace (found “glock”). Edit your listing
  to remove it."}`.
- **The form says it up front:** a "What can’t I sell?" note under Description, from the
  `not_allowed` list in the form's context.
- **Older listings:** `python manage.py check_listings` (add `--include-sold` for sold ones) lists
  listings that break the rules today. It only reports; delete them in `/admin` if needed.
- **It checks text, not photos.** Telling what's in a photo would need an image-recognition service.
- **To change the rules,** edit `RULES` in `market/moderation.py` (`terms` to block, `allow` for
  harmless phrases) and add a case to `market/test_moderation.py`.

## Pages (GET)

| URL | Template | Data |
|---|---|---|
| `/market` | `market/browse.html` | `listings` (one page), `has_more`, `next_page`, `filters`, `categories`, `sorts`, `price_filter_max`, `saved_ids` (listing ids you saved) |
| `/market/mine` | `market/mine.html` | `listings` (available first, then sold), `active_count`, `sold_count` |
| `/market/new` | `market/form.html` | `listing: null`, `v` (defaults), `error`, `error_field`, `categories`, `meetup_spots`, `limits` |
| `/market/<id>` | `market/detail.html` | `listing`, `is_seller`, `relation`, `sold_to` (seller only), `is_saved`, `is_pursued` |
| `/market/<id>/edit` | `market/form.html` | same as `new`, with `listing` and its current values in `v`. **404 for anyone but the seller.** |

**Browse query:** `?q=` (words in the title or description), `&category=Bikes&category=Tickets`
(repeat for several), `&min=` and `&max=` ($0–$500; `max=500` means "and up"), `&free=1`,
`&sort=newest|price_low|price_high`, `&page=` (24 per page). Bad values fall back to the
defaults instead of failing.

**A listing in JSON:**
```json
{
  "id": "l_fridge", "url": "/market/l_fridge", "title": "Mini-fridge",
  "description": "Works great…", "price": "40.00", "price_label": "$40", "price_suffix": "",
  "is_free": false, "category": "Furniture", "meetup_spot": "O’Neill Library lobby",
  "status": "available", "is_sold": false, "cover_url": "/media/listings/l_fridge-0.png",
  "photos": [{"id": 1, "url": "/media/listings/l_fridge-0.png", "order": 0}],
  "seller": {"id": "u_sarah", "url": "/u/u_sarah", "name": "Sarah K.", "name_year": "Sarah K. ’26",
             "initials": "SK", "photo_url": ""},
  "sold_at": null, "created_at": "2025-10-17T16:30:00-04:00", "updated_at": "…"
}
```
In templates, `listing` is the model object itself, so `{{ listing.title }}`,
`{{ listing.price|price_text }}`, `{{ listing.cover_url }}`, `{% for p in listing.photos.all %}`
and `{{ listing.seller.name }}` all work.

**Detail extras:**
- `is_seller` is true when you own the listing. Show Edit, Mark as sold and Delete only then.
- `relation` is you → the seller: `self`, `connected`, `sent`, `received` or `none`. That's
  what **#4** needs to choose between "Message seller" (connected), "Request sent" (sent),
  and "Connect to message" (none).
- `is_pursued` is true once you've sent the seller a direct message or connection request from this listing.
- **Message seller:** `POST /market/<id>/message` with `text`. Connected: the message goes into
  your one direct chat with the seller, tagged with the listing (the chat shows an "About" card).
  Not connected: a connection request goes to the seller with the message as its note
  (`About “Mini-fridge”: …`), and `relation` becomes `sent`. If the seller already asked to
  connect with you, sending accepts that request and messages them. The profile's
  Marketplace tab lists these listings under **Contacted sellers**, on your own profile only.
  Connection requests include the listing in that history as soon as they are sent.
- `sold_to` is the buyer, only for the seller (`null` for everyone else, and for "Someone not on
  Turma").

## Actions (POST)

All of these need the CSRF token and `@require_POST` (a GET returns 405). Send the header
`X-Requested-With: fetch` to get JSON back; plain form posts get a redirect plus a toast.

| URL | Who | Form fields | JSON on success |
|---|---|---|---|
| `/market/new` | anyone | `title`, `description`, `price`, `price_suffix`, `category`, `meetup_spot`, `photos` (1–6 files) | `toast: "Listing posted"`, `redirect`, `listing` (the new id) |
| `/market/<id>/edit` | seller | the same fields, without photos | `toast: "Listing saved"`, `redirect` |
| `/market/<id>/delete` | seller | – | `toast: "Listing deleted"`, `redirect: "/market/mine"` |
| `/market/<id>/sold` | seller | `buyer` (a student id, or empty for "Someone not on Turma") | `toast: "Marked as sold"`, `status_value: "sold"` |
| `/market/<id>/relist` | seller | – | `toast`, `status_value: "available"` |
| `/market/<id>/photos` | seller | `photo` (one file) | `toast: "Photo added"`, `photo: {id, url, order}` |
| `/market/<id>/photos/<photo_id>/delete` | seller | – | `toast: "Photo removed"` |
| `/market/<id>/save` | anyone but the seller | – | `toast: "Saved to your profile"`, `saved: true` (saving twice is fine; a sold listing can't be saved) |
| `/market/<id>/message` | anyone but the seller | `text` | connected: `toast: "Message sent"`, `outcome: "sent"`, `redirect: "/messages/<chat>"` · not connected: `toast`, `outcome: "requested"`, `relation: "sent"` |
| `/market/<id>/unsave` | anyone | – | `toast: "Removed from saved"`, `saved: false` (fine if it wasn't saved) |

**Errors** come back with status 400 as `{"ok": false, "error": "Add a title.", "field": "title"}`.
`field` is `title`, `description`, `price`, `price_suffix`, `category`, `meetup_spot` or `photos`,
so the form can show the message under the right input. A plain form post to `new` or `edit`
re-renders the form with `error`, `error_field`, and what the student typed in `v`.

## Functions teammates can call (`market/services.py`)

| Function | For | Returns |
|---|---|---|
| `listings_by(user, include_sold=True, viewer=None)` | **#2** profile listings tab | the student's listings, newest first, each with `status`; empty if `viewer` has a block with them |
| `mine(me)` | "Your listings" | my listings, available first |
| `is_seller(me, listing)` | showing seller-only buttons | `True` / `False` |
| `visible(me, listing)` | **#4** before linking a chat to a listing | `False` if there's a block with the seller |
| `browse(me, Filters(...))` | anything listing-like | `(listings, has_more)` |
| `save_listing(me, listing)` / `unsave_listing(me, listing)` | the Save button | – (raises `ServiceError` for your own, a sold or a blocked listing) |
| `is_saved(me, listing)`, `saved_ids(me)` | showing the Save button's state | `True` / `False`, a set of ids |
| `contact_seller(me, listing, text)` | Message seller / Connect to message | `(thread, "sent")` or `(None, "requested")`; raises `ServiceError` for your own, sold or blocked listings, an empty message, or a request still pending |
| `pursued_by(me)`, `is_pursued(me, listing)` | the profile's **Contacted sellers** list (only ever your own) | listings I contacted the seller about, most recent first; sold ones stay, blocked sellers are left out |
| `saved_by(me)` | the profile's **Saved** list (only ever your own) | listings, most recently saved first; sold ones stay (status `sold`), blocked sellers are left out |

Each listing's seller and photos are loaded in advance, so looping over `listing.photos.all()` or
`listing.seller` in a template doesn't run extra queries.

## Demo data

`python manage.py seed` loads the ten listings from the spec (§9.6) across every category:
- Jordan sells a Data Science textbook and Econ notes, and has **sold** a mini speaker to someone
  not on Turma, so the seller view can be demoed.
- Sarah has a mini-fridge (3 photos), a bike, and a lamp she **sold to Jordan**.

The demo photos are plain color squares made in code (`market/demo.py`), so there are no
downloaded images. Real uploads look like real photos.

## Frontend

Laid out like Facebook Marketplace, with cards built like the event cards so listings and events
look like one family. The Market buttons in `tabbar.html` and `snav.html` are live.

| Page | What's on it |
|---|---|
| `/market` | Desktop: a left rail (search, Browse all / Your listings / Saved, Create new listing, then the filters: sort, price range, Free only, categories) beside a photo grid. Phones: tabs, a search bar, a filter sheet, a category chip strip and two compact cards per row. Each filter in use shows as a chip with ✕. |
| `/market/<id>` | The photos on a dark stage (arrows, thumbnails, ←/→ keys) beside the price tile, title, Save, Share, the message box (quick replies "Still available?", "Make an offer" and "Meet up"; sends a connection request when you aren't connected), details, the meetup spot with safety tips, and the seller. The seller gets Edit, Mark as sold ("Who bought it?" lists the students who contacted the seller about it, plus "Someone not on Turma"), Relist and Delete. |
| `/market/new`, `/edit` | One form: photos (thumbnails with ✕, the first one is the cover), title, price and price note, category tiles, description, meetup spot. A live preview card sits beside it on desktop. Editing adds and removes photos in place. |
| `/market/mine` | Active and Sold counts, then two grids. |
| `/market/saved` | **New page.** Your saved listings, then the ones you messaged a seller about. |

**The card** (`market/_card.html`): the event card's layout, with the photo where the banner goes,
a **price tile** where the date tile goes, **Save / Saved** where RSVP goes, the category tag,
the title, two lines of description, then the meetup spot and "Listed 2h ago" on the left and the
seller on the right. The seller sees **Edit** in place of Save. Listings without photos show the
category's icon on a gradient.

**Files:** `templates/market/*`, `static/css/market.css`, `static/js/market.js` (Save toggle, the
gallery, the live preview and photo thumbnails, cleaner filter URLs) and
`market/templatetags/market_tags.py`. Every page works without JavaScript: Save, filters and
photo uploads fall back to plain form posts.

**Small backend additions:** `services.inquirers(listing)` (the "Who bought it?" choices; the
detail page passes it as `buyers`, to the seller only) and the `/market/saved` page.

## Not built here (open for the team)

- Ratings, move-out mode, reporting a listing: not in our split yet.

## Tests

```bash
.venv/bin/python manage.py test market
```
`market/tests.py` covers the rules, `market/test_pages.py` covers every URL (as JSON),
`market/test_frontend.py` covers the rendered pages, and `market/test_moderation.py` covers the item
checker. Tests write
uploaded files to a temporary folder (`core/test_runner.py`), never to `media/`.
