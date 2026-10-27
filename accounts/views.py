"""Account pages: onboarding steps 2–5, your profile, other students' profiles and settings
(spec §11.1, §11.9, §11.10). Rules live in accounts.services; views only gather and render."""

import copy
import os
import uuid

from django.contrib.auth import logout
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.template.loader import get_template, render_to_string
from django.template import TemplateDoesNotExist
from django.urls import path
from django.utils.html import format_html
from django.views.decorators.http import require_POST

from core.clock import now
from core.constants import CATEGORY_INTERESTS, CLASS_YEARS, INTERESTS, MAJORS, MINORS
from core.fmt import and_list
from core.interests import MAX_INTERESTS, MIN_INTERESTS, themed_chips
from core.http import done
from core.templatetags.turma import avatar

from . import services as svc
from .forms import clean_interests, clean_profile, clean_year_major, interests_error
from .models import User

YM_FIELDS = ("class_year", "major", "second_major", "minor")
MAX_PHOTO_BYTES = 5 * 1024 * 1024


def _interest_chips(selected) -> list[dict]:
    """The picker's chips grouped by theme: [{theme, chips: [{name, icon, on}]}]."""
    return themed_chips(selected)


def _choices() -> dict:
    return {"class_years": CLASS_YEARS, "majors": MAJORS, "minors": MINORS}


# ---------------------------------------------------------------- onboarding draft
# Answers not yet saved to the database are kept in the session, so Back keeps them (spec §11.1).

def _draft_key(user: User) -> str:
    return f"ob_draft:{user.pk}"


def _draft(request: HttpRequest) -> dict:
    return dict(request.session.get(_draft_key(request.user), {}))


def _save_draft(request: HttpRequest, draft: dict) -> None:
    request.session[_draft_key(request.user)] = draft


def _redirect(url: str) -> HttpResponseRedirect:
    return HttpResponseRedirect(url)


# ---------------------------------------------------------------- photo (onboarding step 2 + profile)

def _photo_fragments(request: HttpRequest, photo_action: str) -> dict:
    ctx = {"me": request.user, "photo_action": photo_action}
    out = {
        f'[data-photo-row="{p}"]': render_to_string("accounts/_photo_row.html", {**ctx, "p": p}, request=request)
        for p in ("m", "d")
    }
    out["[data-photo-av]"] = render_to_string("accounts/_photo_av.html", ctx, request=request)
    out['[data-photo-opts="overlay"]'] = render_to_string("accounts/_photo_opts_inner.html", ctx, request=request)
    out['[data-photo-opts="inline"]'] = render_to_string("accounts/_photo_opts_inner.html", {**ctx, "photo_inline": True}, request=request)
    out["[data-me-av]"] = format_html('<span data-me-av style="display:contents">{}</span>', avatar(request.user))  # desktop nav
    return out


@require_POST
def photo(request: HttpRequest) -> HttpResponse:
    """Upload a new photo (image, ≤ 5 MB), remove it (initials), or go back to the Google photo."""
    me = request.user
    action = request.POST.get("action", "upload")
    if action == "upload":
        f = request.FILES.get("photo")
        if not f:
            return done(request, error="Choose a photo to upload.")
        if not (getattr(f, "content_type", "") or "").startswith("image/"):
            return done(request, error="Choose an image file.")
        if f.size > MAX_PHOTO_BYTES:
            return done(request, error="Images can be up to 5 MB.")
        if me.photo:
            me.photo.delete(save=False)
        ext = os.path.splitext(f.name)[1].lower()[:6] or ".jpg"
        f.name = f"{me.pk}-{uuid.uuid4().hex[:8]}{ext}"  # a new URL each save, so browsers don't show the cached old photo
        me.photo = f
        me.save(update_fields=["photo"])
        toast = "Photo updated"
    elif action == "remove":
        if me.photo:
            me.photo.delete(save=False)
        me.photo = ""
        me.use_google_photo = False
        me.save(update_fields=["photo", "use_google_photo"])
        toast = "Photo removed"
    elif action == "google":
        if me.photo:
            me.photo.delete(save=False)
        me.photo = ""
        me.use_google_photo = True
        me.save(update_fields=["photo", "use_google_photo"])
        toast = "Using your Google photo"
    else:
        return done(request, error="Couldn’t save. Try again.")
    return done(request, toast=toast, replace=_photo_fragments(request, request.path))


# ---------------------------------------------------------------- step 2: class year and major

def year_major(request: HttpRequest) -> HttpResponse:
    me = request.user
    draft = _draft(request)
    if request.method == "POST":
        if request.POST.get("go") == "back":
            # Back signs out and returns to /welcome; the draft survives the new session.
            draft["ym"] = {k: request.POST.get(k, "") for k in YM_FIELDS}
            key = _draft_key(me)
            logout(request)
            request.session[key] = draft
            return _redirect("/welcome")
        data, errors = clean_year_major(request.POST)
        if errors:
            return render(request, "accounts/onboarding_year_major.html",
                          {"values": data, "errors": errors, "step": 2, **_choices()}, status=400)
        for k, v in data.items():
            setattr(me, k, v)
        me.save(update_fields=list(data))
        draft.pop("ym", None)
        _save_draft(request, draft)
        return _redirect("/onboarding/interests")
    values = draft.get("ym") or {k: getattr(me, k) for k in YM_FIELDS}
    return render(request, "accounts/onboarding_year_major.html",
                  {"values": values, "errors": {}, "step": 2, **_choices()})


# ---------------------------------------------------------------- step 3: interests

def _club_matches(request: HttpRequest, interests: list[str]) -> list[dict]:
    """Live suggestion list (desktop step 3): every club matching the chosen (possibly unsaved)
    interests, best match first. It grows as more interests are picked."""
    from clubs.services import state, suggest_clubs

    if not interests:
        return []
    probe = copy.copy(request.user)
    probe.interests = list(interests)
    picked = set(interests)
    out = []
    for s in suggest_clubs(probe, include_member=True, only_matches=True):
        club = s.club
        if not picked & set(club.interests or CATEGORY_INTERESTS.get(club.category, [])):
            continue  # matched only through the major: not about these chips
        st = state(request.user, club)
        out.append({"club": club, "member": st.is_member, "requested": st.requested, "members": st.member_count,
                    "because": ", ".join(i for i in interests if i in (club.interests or []))})
    return out


def _interests_ctx(request: HttpRequest, selected: list[str], error: str = "") -> dict:
    return {
        "step": 3, "chips": _interest_chips(selected), "count": len(selected), "error": error,
        "min_interests": MIN_INTERESTS, "max_interests": MAX_INTERESTS,
        "suggestions": _club_matches(request, selected),
    }


def interests(request: HttpRequest) -> HttpResponse:
    me = request.user
    draft = _draft(request)
    if request.method == "POST":
        picked = clean_interests(request.POST)
        go = request.POST.get("go")
        if go == "back":
            draft["interests"] = picked
            _save_draft(request, draft)
            return _redirect("/onboarding/year-major")
        if error := interests_error(picked):  # not optional: pick MIN_INTERESTS to MAX_INTERESTS
            return render(request, "accounts/onboarding_interests.html", _interests_ctx(request, picked, error), status=400)
        me.interests = picked
        me.save(update_fields=["interests"])
        draft.pop("interests", None)
        _save_draft(request, draft)
        return _redirect("/onboarding/clubs")
    return render(request, "accounts/onboarding_interests.html",
                  _interests_ctx(request, draft.get("interests", me.interests)))


def interests_suggest(request: HttpRequest) -> HttpResponse:
    picked = clean_interests(request.GET)
    html = render_to_string("accounts/_ob_suggest.html", {"suggestions": _club_matches(request, picked)}, request=request)
    return JsonResponse({"ok": True, "html": html})


# ---------------------------------------------------------------- step 4: clubs + one event

def clubs_step(request: HttpRequest) -> HttpResponse:
    from clubs.services import state, suggest_clubs
    from events.services import price_pill, rsvp_state

    me = request.user
    cards = []
    for s in suggest_clubs(me, include_member=True, limit=2):
        st = state(me, s.club)
        cards.append({"club": s.club, "reason": s.reason, "member": st.is_member, "requested": st.requested,
                      "members": st.member_count})
    ev = svc.onboarding_event(me)
    event = None
    if ev:
        event = {"ev": ev, "state": rsvp_state(me, ev), "price": price_pill(ev)}
    return render(request, "accounts/onboarding_clubs.html", {"step": 4, "cards": cards, "event": event})


# ---------------------------------------------------------------- step 5: people + done

def people_step(request: HttpRequest) -> HttpResponse:
    by = request.GET.get("by", "year")
    by = by if by in ("year", "interest", "club") else "year"
    rows = svc.onboarding_people(request.user, by)
    return render(request, "accounts/onboarding_people.html", {"step": 5, "by": by, "rows": rows})


@require_POST
def onboarding_done(request: HttpRequest) -> HttpResponse:
    me = request.user
    me.onboarding_complete = True
    me.save(update_fields=["onboarding_complete"])
    request.session.pop(_draft_key(me), None)
    return done(request, redirect="/")


# ---------------------------------------------------------------- your profile

def _mark_sold_available() -> bool:
    """components/mark_sold.html is owned by the market pages; render its trigger only once it exists."""
    try:
        get_template("components/mark_sold.html")
        return True
    except TemplateDoesNotExist:
        return False


def _profile_ctx(request: HttpRequest) -> dict:
    from market.services import mine

    me = request.user
    rsvps = [r.event for r in me.rsvps.select_related("event").filter(event__end__gt=now()).order_by("event__start")]
    memberships = list(me.memberships.select_related("club").order_by("club__name"))
    listings = mine(me)
    active = sum(1 for x in listings if not x.is_sold)
    people = [c.other(me) for c in svc.accepted_connections(me)]
    suggestion = next(iter(svc.suggest_people(me, limit=1)), None)
    tab = request.GET.get("tab", "rsvps")
    return {
        "major_text": svc.major_line(me),
        "rsvps": rsvps,
        "memberships": memberships,
        "listings": listings,
        "active_count": active,
        "sold_count": len(listings) - active,
        "people": people,
        "suggestion": suggestion,
        "suggestion_line": svc.major_line(suggestion.user) if suggestion and svc.can_see_major(me, suggestion.user)
        else (f"Class of {suggestion.user.class_year}" if suggestion else ""),
        "tab": tab if tab in ("rsvps", "clubs", "listings", "following") else "rsvps",
        "interest_chips": list(me.interests),
        "privacy_short": {k: svc.PRIVACY_SHORT.get(getattr(me, k), "Everyone") for k in ("privacy_bio_interests", "privacy_major_minor")},
        "privacy_long": {k: svc.PRIVACY_LONG.get(getattr(me, k), "Everyone") for k in ("privacy_bio_interests", "privacy_major_minor")},
        "privacy_labels": svc.PRIVACY_SHORT,
        "has_mark_sold": _mark_sold_available(),
        "photo_action": "/profile/photo",
    }


def _edit_ctx(me: User, values: dict | None = None, errors: dict | None = None) -> dict:
    v = values or {
        "class_year": me.class_year, "major": me.major, "second_major": me.second_major,
        "minor": me.minor, "bio": me.bio, "interests": me.interests,
        "privacy_bio_interests": me.privacy_bio_interests, "privacy_major_minor": me.privacy_major_minor,
    }
    v.setdefault("privacy_bio_interests", me.privacy_bio_interests)
    v.setdefault("privacy_major_minor", me.privacy_major_minor)
    return {
        "values": v, "errors": errors or {}, "edit_chips": _interest_chips(v.get("interests", [])),
        "privacy_options": list(svc.PRIVACY_LONG.items()), **_choices(),
    }


def profile(request: HttpRequest) -> HttpResponse:
    ctx = _profile_ctx(request)
    ctx.update(_edit_ctx(request.user))
    ctx["edit_open"] = request.GET.get("edit") == "1"
    return render(request, "accounts/profile.html", ctx)


def profile_edit(request: HttpRequest) -> HttpResponse:
    """[M] Edit profile page. [D] the same URL shows the profile with the Edit profile modal open."""
    me = request.user
    if request.method == "POST":
        data, errors = clean_profile(request.POST)
        if errors:
            ctx = _profile_ctx(request)
            ctx.update(_edit_ctx(me, data, errors))
            ctx["edit_open"] = True
            return render(request, "accounts/profile_edit.html", ctx, status=400)
        for k, v in data.items():
            setattr(me, k, v)
        me.save(update_fields=list(data))
        return done(request, toast="Profile updated", redirect="/profile")
    ctx = _profile_ctx(request)
    ctx.update(_edit_ctx(me))
    ctx["edit_open"] = True
    return render(request, "accounts/profile_edit.html", ctx)


# ---------------------------------------------------------------- other student

def user_profile(request: HttpRequest, user_id: str) -> HttpResponse:
    from market.services import saved as saved_listings

    me = request.user
    if user_id == me.pk:
        return _redirect("/profile")
    other = get_object_or_404(User, pk=user_id, is_staff=False)
    rel = svc.relation(me, other)
    if rel == "blocked":
        raise Http404
    connected = rel == "connected"
    see_bio = svc.can_see_bio(me, other)
    see_major = svc.can_see_major(me, other)
    see_details = svc.can_see_connection_details(me, other)
    memberships = list(other.memberships.select_related("club").filter(club__status="approved").order_by("club__name")) if see_details else []
    listings = list(other.listings.order_by("status", "-created_at")) if connected else []
    saved_ids = {x.pk for x in saved_listings(me)}
    hidden = ([] if see_bio else ["bio", "interests"]) + ["clubs", "RSVPs"]
    conn = svc.connection_with(me, other) if connected else None
    lines = []
    if see_major and other.major:
        lines.append(f"{other.major} major")
    if connected and memberships:
        lines.append(memberships[0].club.name)
    ctx = {
        "u": other,
        "rel": rel,
        "connected": connected,
        "see_bio": see_bio,
        "memberships": memberships,
        "tiles": [{"item": x, "saved": x.pk in saved_ids} for x in listings],
        "connected_line": " · ".join(lines),
        "plain_line": " · ".join(
            ([f"{other.major} major"] if see_major and other.major else [])
            + ([f"Class of {other.class_year}"] if other.class_year and other.class_year != "Grad" else (["Grad student"] if other.class_year else []))
        ),
        "lock_text": f"{other.first}’s {and_list(hidden)} are only visible to connections.",
        "since": conn.accepted_at if conn else None,
        "interest_chips": list(other.interests) if see_bio else [],
        "from_market": request.GET.get("from") == "market",
        "tab": request.GET.get("tab") if request.GET.get("tab") in ("clubs", "listings") else "clubs",
    }
    return render(request, "accounts/user.html", ctx)


# ---------------------------------------------------------------- settings

# Desktop Off / Instant rows (spec §11.10): field, icon, avatar color, title, description.
DESK_PREFS = [
    ("pref_connection_requests", "users", "c2", "Connection requests", "New requests to you, and when yours is accepted"),
    ("pref_messages", "chat", "c5", "Messages", "New direct messages from connections"),
    ("pref_rsvps", "ticket", "c3", "RSVPs to my events", "When someone RSVPs to an event you posted"),
    ("pref_event_reminders", "ticket", "c4", "Events", "Reminders for events you’re going to"),
    ("pref_clubs", "users", "c3", "Clubs", "Announcements (1 per week max)"),
    ("pref_market", "bag", "c2", "Market", "Inquiries about your listings"),
]


def _settings_ctx(request: HttpRequest, section: str, track_form: str = "") -> dict:
    me = request.user
    return {
        "section": section,
        "track_form": track_form,
        "privacy_long": {k: svc.PRIVACY_LONG.get(getattr(me, k), "Everyone") for k in ("privacy_bio_interests", "privacy_major_minor")},
        "privacy_options": list(svc.PRIVACY_LONG.items()),
        "privacy_labels": svc.PRIVACY_LONG,
        "prefs": [
            {"field": f, "icon": i, "color": c, "title": t, "desc": d, "on": getattr(me, f)}
            for f, i, c, t, d in DESK_PREFS
        ],
    }


def settings_view(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        svc.save_preferences(request.user, request.POST)
        return done(request, toast="Preferences saved")
    return render(request, "accounts/settings.html", _settings_ctx(request, "notifications", "settings-form"))


def settings_privacy(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        svc.save_preferences(request.user, request.POST)
        return done(request, toast="Preferences saved")
    return render(request, "accounts/settings_privacy.html", _settings_ctx(request, "privacy", "privacy-form"))


def settings_verification(request: HttpRequest) -> HttpResponse:
    return render(request, "accounts/settings_verification.html", _settings_ctx(request, "verification"))


def settings_blocked(request: HttpRequest) -> HttpResponse:
    ctx = _settings_ctx(request, "blocked")
    ctx["blocked_people"] = list(svc.blocked_people(request.user))
    return render(request, "accounts/settings_blocked.html", ctx)


def settings_safety(request: HttpRequest) -> HttpResponse:
    return render(request, "accounts/settings_safety.html", _settings_ctx(request, "safety"))


urlpatterns = [
    path("onboarding/year-major", year_major, name="ob_year_major"),
    path("onboarding/photo", photo, name="ob_photo"),
    path("onboarding/interests", interests, name="ob_interests"),
    path("onboarding/interests/suggest", interests_suggest, name="ob_interests_suggest"),
    path("onboarding/clubs", clubs_step, name="ob_clubs"),
    path("onboarding/people", people_step, name="ob_people"),
    path("onboarding/done", onboarding_done, name="ob_done"),
    path("profile", profile, name="profile"),
    path("profile/edit", profile_edit, name="profile_edit"),
    path("profile/photo", photo, name="profile_photo"),
    path("u/<str:user_id>", user_profile, name="user_profile"),
    path("settings", settings_view, name="settings"),
    path("settings/privacy", settings_privacy, name="settings_privacy"),
    path("settings/verification", settings_verification, name="settings_verification"),
    path("settings/blocked", settings_blocked, name="settings_blocked"),
    path("settings/safety", settings_safety, name="settings_safety"),
]
