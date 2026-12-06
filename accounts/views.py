"""Account pages: onboarding steps 2–4, your profile, other students' profiles and settings
(spec §11.1, §11.9, §11.10). Rules live in accounts.services; views only gather and render."""

import os
import uuid

from django.contrib.auth import logout
from django.db.models import Count, QuerySet
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.template.loader import render_to_string
from django.urls import path
from django.utils.html import format_html
from django.views.decorators.http import require_POST

from core.constants import CLASS_YEARS, INTERESTS, MAJORS, MINORS
from core.fmt import and_list
from core.interests import MAX_INTERESTS, MIN_INTERESTS, themed_chips
from core.http import done
from core.templatetags.turma import avatar

from events.cards import card_views
from events.services import past_for_user, upcoming_for_user
from market import services as market

from . import services as svc
from .forms import clean_interests, clean_profile, clean_year_major, interests_error
from .models import User

YM_FIELDS = ("class_year", "major", "second_major", "minor")
MAX_PHOTO_BYTES = 4 * 1024 * 1024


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
    """Upload a new photo (image, ≤ 4 MB), remove it (initials), or go back to the Google photo."""
    me = request.user
    action = request.POST.get("action", "upload")
    if action == "upload":
        f = request.FILES.get("photo")
        if not f:
            return done(request, error="Choose a photo to upload.")
        if not (getattr(f, "content_type", "") or "").startswith("image/"):
            return done(request, error="Choose an image file.")
        if f.size > MAX_PHOTO_BYTES:
            return done(request, error="Images can be up to 4 MB.")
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




def _interests_ctx(request: HttpRequest, selected: list[str], error: str = "") -> dict:
    return {
        "step": 3, "chips": _interest_chips(selected), "count": len(selected), "error": error,
        "min_interests": MIN_INTERESTS, "max_interests": MAX_INTERESTS,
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
        return _redirect("/onboarding/people")
    return render(request, "accounts/onboarding_interests.html",
                  _interests_ctx(request, draft.get("interests", me.interests)))










# ---------------------------------------------------------------- step 4: people + done

def people_step(request: HttpRequest) -> HttpResponse:
    by = request.GET.get("by", "year")
    by = by if by in ("year", "interest") else "year"
    rows = svc.onboarding_people(request.user, by)
    return render(request, "accounts/onboarding_people.html", {"step": 4, "by": by, "rows": rows})


@require_POST
def onboarding_done(request: HttpRequest) -> HttpResponse:
    me = request.user
    me.onboarding_complete = True
    me.save(update_fields=["onboarding_complete"])
    request.session.pop(_draft_key(me), None)
    return done(request, redirect="/")


# ---------------------------------------------------------------- your profile


# Profile tabs (?tab=): Connections, value "following" (your own profile only) · Events · Clubs · Marketplace.
PROFILE_TABS = ("following", "upcoming", "clubs", "listings")
USER_TABS = PROFILE_TABS[1:]


def _club_rows(user: User) -> QuerySet:
    """The student's club memberships (with each club's `member_count`), A–Z by club name."""
    return (user.club_memberships.select_related("club")
            .annotate(member_count=Count("club__memberships", distinct=True)).order_by("club__name"))


def _tab_counts(upcoming: list, clubs: list, listings: list) -> dict[str, int]:
    """Counts shown on the activity tab labels ("Clubs · 3"); 0 shows no count."""
    return {"upcoming": len(upcoming), "clubs": len(clubs), "listings": len(listings)}


def _events_view(request: HttpRequest) -> str:
    """The Events tab's Upcoming / Past switch (?events=past)."""
    return "past" if request.GET.get("events") == "past" else "upcoming"


def _profile_tab(request: HttpRequest, allowed: tuple[str, ...]) -> str:
    tab = request.GET.get("tab", "")
    return tab if tab in allowed else allowed[0]


def _profile_ctx(request: HttpRequest) -> dict:
    me = request.user
    upcoming, clubs, selling = upcoming_for_user(me, me), list(_club_rows(me)), market.mine(me)
    people = [c.other(me) for c in svc.accepted_connections(me)]
    suggestion = next(iter(svc.suggest_people(me, limit=1)), None)
    return {
        "major_text": svc.major_line(me), "people": people, "suggestion": suggestion,
        "suggestion_line": svc.major_line(suggestion.user) if suggestion and svc.can_see_major(me, suggestion.user)
            else (f"Class of {suggestion.user.class_year}" if suggestion else ""),
        "tab": _profile_tab(request, PROFILE_TABS), "interest_chips": list(me.interests),
        "privacy_short": {k: svc.PRIVACY_SHORT.get(getattr(me, k), "Everyone") for k in ("privacy_bio_interests", "privacy_major_minor")},
        "privacy_long": {k: svc.PRIVACY_LONG.get(getattr(me, k), "Everyone") for k in ("privacy_bio_interests", "privacy_major_minor")},
        "privacy_labels": svc.PRIVACY_SHORT, "photo_action": "/profile/photo",
        # Events tab: what you're going to or hosting; Past = the last 30 days.
        "upcoming_events": upcoming,
        "upcoming_cards": card_views(me, upcoming),
        "past_cards": card_views(me, past_for_user(me, me)), "events_view": _events_view(request),
        "profile_clubs": clubs,
        # Marketplace tab: what you're selling (available first, then sold), saved and contacted sellers about.
        "my_listings": selling, "saved_listings": market.saved_by(me),
        # Listings you contacted sellers about, shown only on your own profile.
        "pursued_listings": market.pursued_by(me),
        "tab_counts": _tab_counts(upcoming, clubs, selling),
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
    conn = svc.connection_with(me, other) if connected else None
    hidden = [] if see_bio else ["bio", "interests"]
    major = f"{other.major} major" if see_major and other.major else ""
    year = "Grad student" if other.class_year == "Grad" else (f"Class of {other.class_year}" if other.class_year else "")
    upcoming = upcoming_for_user(me, other)
    clubs = list(_club_rows(other)) if connected and other.privacy_clubs == "connections" else []
    # Stable sort: available first, newest first within each.
    selling = sorted(market.listings_by(other, viewer=me), key=lambda x: x.is_sold)
    return render(request, "accounts/user.html", {
        "u": other, "rel": rel, "connected": connected, "see_bio": see_bio,
        "connected_line": major, "plain_line": " · ".join(x for x in (major, year) if x),
        "lock_text": f"{other.first}’s {and_list(hidden)} are only visible to connections." if hidden else "",
        "since": conn.accepted_at if conn else None,
        "interest_chips": list(other.interests) if see_bio else [],
        "tab": _profile_tab(request, USER_TABS),
        "profile_clubs": clubs,
        "clubs_private": other.privacy_clubs == "private",
        # Their RSVPs and hosted events, limited to events this viewer is allowed to see.
        "upcoming_events": upcoming,
        "upcoming_cards": card_views(me, upcoming),
        "past_cards": card_views(me, past_for_user(me, other)), "events_view": _events_view(request),
        # Their listings, available first (never what they saved).
        "their_listings": selling,
        "tab_counts": _tab_counts(upcoming, clubs, selling),
    })



# ---------------------------------------------------------------- settings

def _settings_ctx(request: HttpRequest, section: str, track_form: str = "") -> dict:
    me = request.user
    return {
        "section": section,
        "track_form": track_form,
        "privacy_long": {k: svc.PRIVACY_LONG.get(getattr(me, k), "Everyone") for k in ("privacy_bio_interests", "privacy_major_minor")},
        "privacy_options": list(svc.PRIVACY_LONG.items()),
        "privacy_labels": svc.PRIVACY_LONG,
        # One In-app / Email / Both control per notification type (spec §8).
        "prefs": [
            {"field": t.field, "icon": t.icon, "color": t.color, "title": t.title, "desc": t.desc,
             "value": getattr(me, t.field)}
            for t in svc.NOTIFICATION_TYPES.values()
        ],
        "channels": list(svc.CHANNELS.items()),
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
