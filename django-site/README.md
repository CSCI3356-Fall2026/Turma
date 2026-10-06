# Turma (Django version)

Turma rebuilt with **only HTML, CSS and Django**, with no JavaScript. The structure follows the `Djago` blog project:
a `csse` project folder plus one app (`turma`) with models, views, urls, admin and `templates/turma/`.

## Run it

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate        # creates db.sqlite3 and loads the demo data
python manage.py runserver
```

Open http://127.0.0.1:8000/ for Home or http://127.0.0.1:8000/welcome/ for onboarding.
To use the admin, run `python manage.py createsuperuser` and then open `/admin/`.

## How the old JavaScript was replaced

| Prototype (JS) | Now |
| --- | --- |
| Hash router (`#/events`) | Django URLs in `turma/urls.py` |
| Feed / profile / club tabs | Links with `?tab=` read by the view |
| Modals (new post, new club, edit profile…) | Their own pages with ModelForms, using `CreateView` and `UpdateView` like the blog |
| Notification + Create dropdowns, messages dock, filters | `<details>` / `<summary>` |
| Like, RSVP, follow, save, connect, accept, mark sold | Small POST forms that update the database |
| Toasts | Django `messages` with a CSS fade-out animation |
| Chips, segmented buttons, switches | Real checkboxes and radios styled with CSS `:checked` / `:has()` |
| Infinite event feed | "Show more" link (`?limit=`) |
| "Add to calendar" | Downloads an `.ics` file |
| Phone vs desktop layouts | One responsive layout: sidebar on desktop, tab bar under 760px |
| Icon script | `{% icon "name" %}` template tag in `templatetags/turma_tags.py` |

There's no login yet. The seeded student marked `is_current` (Jordan D.) is treated as "you"
(see `context_processors.current_student`). Swapping that for `django.contrib.auth` is the natural next step.

Run the tests with `python manage.py test turma`.
