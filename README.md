# Turma

**Turma** is a campus app made for Boston College students. It puts the things students usually track across group chats, flyers and Facebook groups in one place: what's happening tonight, which clubs to join, who's selling a mini-fridge, and who's going to what.

This is our group project for CSCI 3356 (Software Engineering), Fall 2026. The site is built with **HTML, CSS and Django only**, with no JavaScript.

## Features

- **Home feed**: posts from friends and clubs, events happening soon, and filters by time, price and interest
- **Events**: browse this week or the weekend, filter the full list, RSVP, comment, and download an event to your calendar (`.ics`)
- **Calendar**: a month view of everything you're going to, plus your clubs' meetings, with a one-click calendar sync file
- **Clubs**: suggested clubs, a directory by category, club pages with posts and upcoming sessions, and an officer dashboard for announcements
- **Marketplace**: listings filtered by campus area, category and price, plus saved items and a "mark as sold" button. Only connections can message each other, and every listing has a safe meetup spot.
- **Messages and connections**: direct, group, club and marketplace chats, plus connection requests to accept, decline or cancel
- **Profile and settings**: an editable profile, your clubs and listings, and notification preferences
- **Onboarding**: BC sign-in screen, class year and major, interests, suggested clubs and suggested people

## Quick start

You'll need Python 3.10 or newer.

```bash
git clone https://github.com/CSCI3356-Fall2026/Turma.git
cd Turma/django-site
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate          # creates the database and loads demo data
python manage.py runserver
```

Then open:

- http://127.0.0.1:8000/ for the Home feed
- http://127.0.0.1:8000/welcome/ for the onboarding flow
- http://127.0.0.1:8000/admin/ for the Django admin (run `python manage.py createsuperuser` first)

If port 8000 is already in use, run `python manage.py runserver 8001`. When you're done, stop the server with `Ctrl + C` and leave the venv with `deactivate`.

## Project structure

```
django-site/
├── manage.py
├── requirements.txt
├── csse/                     # Django project settings and root URLs
└── turma/                    # the app
    ├── models.py             # Student, Club, Event, Post, Listing, Thread, Message…
    ├── views.py              # one view (or generic class-based view) per page/action
    ├── urls.py               # every page and form action
    ├── forms.py              # ModelForms for posts, events, clubs, listings, profile
    ├── admin.py
    ├── context_processors.py # sidebar, notifications and messages dock on every page
    ├── templatetags/         # {% icon %} SVG icons, |money, |ago
    ├── migrations/           # 0002_demo_data.py seeds the demo content
    ├── static/turma/turma.css
    └── templates/turma/      # base.html + one template per page, partials/ for shared pieces
```

## How it works without JavaScript

| Interaction | How it's built |
| --- | --- |
| Moving between pages | Django URLs |
| Tabs (feed, profile, club, connections) | Links with `?tab=` that the view reads |
| Pop-up forms (new post, new club, edit profile) | Their own pages using `CreateView` / `UpdateView` |
| Dropdowns, filters, messages dock | HTML `<details>` / `<summary>` |
| Like, RSVP, follow, save, connect, mark sold | Small POST forms that update the database |
| Confirmation toasts | Django messages with a CSS fade-out |
| Chips, segmented buttons, switches | Real checkboxes and radios styled with CSS `:checked` / `:has()` |
| "Load more" events | A `?limit=` link |
| Phone vs. desktop | One responsive layout: sidebar on desktop, tab bar on phones |

## Demo data and current limits

- Running `migrate` loads sample students, clubs, events, posts, listings and chats. Event dates are set relative to when you run it, so "tonight" really is tonight.
- **There's no real login yet.** The seeded student Jordan D. is treated as the signed-in user, and the Google sign-in button on `/welcome/` is a mockup. Replacing this with `django.contrib.auth` and BC Google sign-in is the next big step.
- `csse/settings.py` uses Django's development `SECRET_KEY` and `DEBUG = True`, which is fine locally but must change before any real deployment.

## Running tests

```bash
cd django-site
python manage.py test turma
```

## Contributing

1. Pull the latest `main`: `git checkout main && git pull`
2. Make a branch for your change: `git checkout -b your-feature`
3. Commit and push: `git push -u origin your-feature`
4. Open a pull request on GitHub and ask a teammate to review it

## Team

- Alec Newman
- Jack Whalen
- Devan Lary
- Dylan D'Rozario
- Sushant Shrestha

## License

[MIT](LICENSE)
