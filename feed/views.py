"""Home and New post (spec §11.2–11.3)."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import path

from accounts.services import ServiceError
from clubs.services import my_clubs
from core.clock import ET, now
from core.constants import FILTER_INTERESTS, INTEREST_ICONS
from core.fmt import et, first_name, greeting, major_short, plural
from core.http import done, is_ajax, render_fragment
from events.services import rsvp_state
from market.services import is_saved

from . import services as svc

TABS = ("all", "friends", "suggested")
TAB_LIST = [("all", "All"), ("friends", "Friends & following"), ("suggested", "Suggested")]
FILTERS_KEY = "home_filters"
WHERE_PLACES = ["The Rat", "Reservoir", "O’Neill Library lobby"]
WHEN_CHOICES = [("", "No specific time"), ("tonight", "Tonight 7pm"), ("sat", "Sat 9am"), ("custom", "Pick a date and time…")]


@dataclass
class Flyer:
    ev: object
    state: str
    meta: str


# ---------------------------------------------------------------- filters

def _filters(request: HttpRequest) -> svc.HomeFilters:
    return svc.HomeFilters.from_dict(request.session.get(FILTERS_KEY))


def _apply_filters(request: HttpRequest) -> HttpResponse:
    """GET /?f=1&when=…&free=1&near=1&interest=… saves the Home filters in the session."""
    q = request.GET
    f = svc.HomeFilters(
        when=q.get("when", "") if q.get("when") in ("tonight", "weekend") else "",
        free=q.get("free") == "1",
        near_me=q.get("near") == "1",
        interests=[i for i in FILTER_INTERESTS if i in q.getlist("interest")],
    )
    request.session[FILTERS_KEY] = f.as_dict()
    tab = q.get("tab")
    return redirect(f"/?tab={tab}" if tab in ("friends", "suggested") else "/")


def _interest_chips() -> list[tuple[str, str]]:
    return [(name, INTEREST_ICONS.get(name, "")) for name in FILTER_INTERESTS]


# ---------------------------------------------------------------- new post form

def _post_form(me, data: dict | None = None, errors: dict | None = None, club_id: str = "") -> dict:
    officer = svc.post_as_options(me)
    member = list(my_clubs(me))
    if data is None:
        data = {"as": "", "tags": [], "club_tags": []}
        if club_id:
            if any(c.pk == club_id for c in officer):
                data["as"] = club_id
            if any(c.pk == club_id for c in member):
                data["club_tags"] = [club_id]
    return {
        "as": data.get("as", ""), "link": data.get("link", ""), "body": data.get("body", ""),
        "tags": data.get("tags", []), "club_tags": data.get("club_tags", []),
        "title": data.get("title", ""), "when": data.get("when", ""), "when_at": data.get("when_at", ""),
        "where": data.get("where", ""), "where_other": data.get("where_other", ""),
        "capacity": data.get("capacity", ""),
        "officer_clubs": officer, "member_clubs": member, "errors": errors or {},
        "interests": _interest_chips(), "places": WHERE_PLACES, "when_choices": WHEN_CHOICES,
        "me_first": first_name(me.name),
    }


def _when(choice: str, custom: str) -> datetime | None:
    n = et(now())
    if choice == "tonight":
        return datetime(n.year, n.month, n.day, 19, tzinfo=ET)
    if choice == "sat":
        d = n.date() + timedelta(days=(5 - n.weekday()) % 7)
        start = datetime(d.year, d.month, d.day, 9, tzinfo=ET)
        return start if start > n else start + timedelta(days=7)
    if choice == "custom" and custom:
        try:
            return datetime.fromisoformat(custom).replace(tzinfo=ET)
        except ValueError:
            return None
    return None


def _read_post(request: HttpRequest) -> tuple[dict, svc.NewPost]:
    p = request.POST
    data = {
        "as": p.get("as", ""), "link": p.get("link", ""), "body": p.get("body", ""),
        "tags": [t for t in FILTER_INTERESTS if t in p.getlist("tags")],
        "club_tags": p.getlist("club_tags"),
        "title": p.get("title", ""), "when": p.get("when", ""), "when_at": p.get("when_at", ""),
        "where": p.get("where", ""), "where_other": p.get("where_other", ""), "capacity": p.get("capacity", ""),
    }
    place = data["where_other"].strip() if data["where"] == "other" else data["where"]
    np = svc.NewPost(
        body=data["body"], link=data["link"], as_club_id=data["as"], interest_tags=data["tags"],
        club_tag_ids=data["club_tags"], event_title=data["title"],
        event_start=_when(data["when"], data["when_at"]), event_place=place, capacity=data["capacity"],
    )
    return data, np


# ---------------------------------------------------------------- pages

def home(request: HttpRequest, compose_form: dict | None = None) -> HttpResponse:
    if request.GET.get("f") == "1":
        return _apply_filters(request)
    me = request.user
    tab = request.GET.get("tab") if request.GET.get("tab") in TABS else "all"
    f = _filters(request)
    ctx: dict = {
        "tab": tab,
        "tab_list": TAB_LIST,
        "filters": f,
        "greeting_line": f"{greeting()}, {first_name(me.name)}",
        "tonight_line": svc.tonight_count_line(me),
        "interest_chips": _interest_chips(),
        "compose": compose_form or _post_form(me, club_id=request.GET.get("club", "")),
        "compose_open": compose_form is not None or request.GET.get("compose") == "1",
        "profcard_line": " · ".join(x for x in [
            f"{major_short(me.major)} major" if me.major else "", ", ".join(me.interests)] if x),
        "club_count": my_clubs(me).count(),
        "failed": getattr(request, "fail_mode", False),
    }
    if ctx["failed"]:
        return render(request, "feed/home.html", ctx)

    flyers = [Flyer(ev, rsvp_state(me, ev), svc.flyer_meta(me, ev)) for ev in svc.tonight_events(me, f)]
    sug_ev = svc.suggested_event(me)
    listings = [{"item": x, "saved": is_saved(me, x)} for x in svc.home_listings(me, f)]
    friends_flyer = svc.friends_flyer(me, f)
    club_cards = [{"club": c, "line": f"You follow this club · {svc.next_event_short(ev)}"}
                  for c, ev in svc.followed_club_cards(me)]
    posts_friends = svc.home_posts(me, "friends", f)
    ctx.update({
        "flyers": flyers,
        "posts_all": svc.home_posts(me, "all", f),
        "posts_friends": posts_friends,
        "posts_suggested": svc.home_posts(me, "suggested", f),
        "listings": listings,
        "banner": svc.active_banner(),
        "friends_flyer": friends_flyer,
        "friends_flyer_line": f"{plural(friends_flyer[1], 'friend')} going" if friends_flyer else "",
        "club_cards": club_cards,
        "friends_empty": not posts_friends and not friends_flyer and not club_cards,
        "friends_empty_d": not posts_friends and not friends_flyer,
        "sug_banner_m": svc.suggested_banner(me),
        "sug_banner_d": svc.suggested_banner(me, desktop=True),
        "sug_event": sug_ev,
        "sug_state": rsvp_state(me, sug_ev) if sug_ev else "",
    })
    return render(request, "feed/home.html", ctx)


def post_new(request: HttpRequest) -> HttpResponse:
    """Mobile New post page; also the POST target of the desktop New post modal on Home."""
    me = request.user
    if request.method == "POST":
        data, np = _read_post(request)
        src = "home" if request.POST.get("src") == "home" else "page"
        p = "d" if src == "home" else "m"
        errors = svc.validate_post(np)
        if not errors:
            try:
                svc.create_post(me, np)
            except ServiceError as e:
                return done(request, error=str(e))
            if is_ajax(request):
                messages.success(request, "Posted to BC")  # shown after the redirect
                return done(request, redirect="/")
            return done(request, toast="Posted to BC", redirect="/")
        form = _post_form(me, data, errors)
        if is_ajax(request):
            html = render_fragment("feed/_post_form.html", {"form": form, "p": p}, request)
            return done(request, replace={f"#{p}-post-form": html})
        if src == "home":
            return home(request, compose_form=form)
        return render(request, "feed/post_new.html", {"form": form})
    return render(request, "feed/post_new.html", {"form": _post_form(me, club_id=request.GET.get("club", ""))})


urlpatterns = [
    path("", home, name="home"),
    path("post/new", post_new, name="post_new"),
]
