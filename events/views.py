"""Events pages (spec §11.5): overview /events, all events /events/all (+ JSON page and count
endpoints), event detail /events/<id>, create event /events/new, and the "Alert me" switch."""

from dataclasses import dataclass
from types import SimpleNamespace
from urllib.parse import urlencode

from django.contrib import messages
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import path
from django.views.decorators.http import require_POST

from accounts.models import User
from accounts.services import ServiceError, blocked_ids, friends
from clubs.services import my_clubs, officer_clubs
from core.constants import AREA_PINS, CREATE_EVENT_TYPES, EVENT_PLACES, FILTER_EVENT_TYPES
from core.fmt import et, month_day, today
from core.http import done
from core.views_helpers import calendar_context, parse_day

from . import services as svc
from .models import Event

PAGE_SIZE = 3
OVERVIEW_WHEN = ("tonight", "weekend")
ALL_WHEN = ("tonight", "thisWeek", "weekend", "nextWeek")
ALL_AREAS = ("Upper", "Lower", "Newton", "Mods")


# ---------------------------------------------------------------- shared bits

@dataclass
class Card:
    """One event as shown in lists: the event, my RSVP state and friends going."""

    ev: Event
    state: str
    friends: list[User]

    @property
    def faces(self) -> list[User]:
        return self.friends[:2]

    @property
    def faces3(self) -> list[User]:
        return self.friends[:3]


def _card(me: User, ev: Event) -> Card:
    return Card(ev, svc.rsvp_state(me, ev), svc.friends_going(me, ev))


def _uniq(values: list[str], allowed) -> list[str]:
    out: list[str] = []
    for v in values:
        if v in allowed and v not in out:
            out.append(v)
    return out


def _fail(request: HttpRequest) -> bool:
    return bool(getattr(request, "fail_mode", False))


# ---------------------------------------------------------------- /events

def _overview_filters(request: HttpRequest, area: str) -> tuple[svc.EventFilters, dict]:
    """Mobile chips: Tonight (default) / This weekend (single, deselectable), Free, {usual area}, Music.
    `f=1` marks a submitted chip form, so a deselected When means "all upcoming"."""
    g = request.GET
    submitted = g.get("f") == "1"
    when = g.get("when") if submitted else "tonight"
    when = when if when in OVERVIEW_WHEN else None
    free = g.get("free") == "1"
    area_on = area in g.getlist("area")
    music = "Music" in g.getlist("type")
    f = svc.EventFilters(when=when, free=free, types=("Music",) if music else (), areas=(area,) if area_on else ())
    return f, {"when": when, "free": free, "area_on": area_on, "music": music}


def _desk_filters(request: HttpRequest) -> tuple[svc.EventFilters, dict]:
    """Desktop "Happening this week" chips: This week (default) / Weekend + Free."""
    rng = request.GET.get("range", "week")
    rng = rng if rng in ("week", "weekend") else "week"
    free = request.GET.get("dfree") == "1"
    return svc.EventFilters(when="thisWeek" if rng == "week" else "weekend", free=free), {"range": rng, "free": free}


def overview(request: HttpRequest) -> HttpResponse:
    me = request.user
    if _fail(request):
        return render(request, "events/overview.html", {"failed": True})
    area = svc.usual_area(me)
    upcoming = svc.visible_events(me)

    # Mobile: list / calendar / map
    mf, mstate = _overview_filters(request, area)
    matches = svc.apply_filters(upcoming, mf)
    hero = _card(me, matches[0]) if matches else None
    rows = matches[1:3]

    no_when = svc.EventFilters(free=mf.free, types=mf.types, areas=mf.areas)
    cal_events = svc.apply_filters(upcoming, no_when)
    selected = parse_day(request.GET.get("day")) or today()
    cal_get = request.GET.copy()
    cal_get["view"] = "cal"
    m_cal = calendar_context(SimpleNamespace(GET=cal_get), svc.event_days(cal_events), selected=selected)
    day_rows = [e for e in cal_events if et(e.start).date() == selected]

    pins = []
    for a, (left, top) in AREA_PINS.items():
        n = sum(1 for e in matches if e.area == a)
        if n:
            pins.append({"area": a, "left": left, "top": top, "count": n})
    pin_default = next((p["area"] for p in pins if p["area"] == area), pins[0]["area"] if pins else "")
    view = request.GET.get("view", "list")
    view = view if view in ("list", "cal", "map") else "list"

    # Desktop overview
    df, dstate = _desk_filters(request)
    dmatches = svc.apply_filters(upcoming, df)
    grid = [{"ev": e, "meta": svc.flyer_meta(e)} for e in dmatches[:3]]
    going = [e for e in upcoming if svc.is_going(me, e)]
    selected_ev = going[0] if going else (dmatches[0] if dmatches else (upcoming[0] if upcoming else None))
    sel = _card(me, selected_ev) if selected_ev else None
    dget = request.GET.copy()
    dget.pop("view", None)
    d_cal = calendar_context(SimpleNamespace(GET=dget), svc.event_days(upcoming),
                             selected=parse_day(request.GET.get("day")))
    d_day = parse_day(request.GET.get("day"))
    d_day_rows = [e for e in upcoming if d_day and et(e.start).date() == d_day]
    your_events = [i.event for i in svc.agenda(me, "events") if i.badge == "Going"][:3]

    return render(request, "events/overview.html", {
        "area": area, "mstate": mstate, "hero": hero, "rows": rows, "view": view,
        "hero_line": svc.going_line(me, hero.ev) if hero else "",
        "sel_where": svc.where_text(sel.ev) if sel else "",
        "sel_line": svc.friends_count_line(len(sel.friends), sel.ev.going_count, are=False) if sel else "",
        "m_cal": m_cal, "day_rows": day_rows, "selected_day": month_day(selected),
        "pins": pins, "pin_default": pin_default, "map_rows": matches,
        "keep": {k: request.GET.get(k) for k in ("month", "day") if request.GET.get(k)},
        "dstate": dstate, "grid": grid, "sel": sel, "sel_host": bool(sel and svc.is_host(me, sel.ev)),
        "sel_rsvps": svc.rsvp_list(sel.ev) if sel and svc.is_host(me, sel.ev) else [],
        "d_cal": d_cal, "d_day": d_day, "d_day_label": month_day(d_day) if d_day else "", "d_day_rows": d_day_rows,
        "your_events": your_events,
    })


# ---------------------------------------------------------------- /events/all

def _all_filters(request: HttpRequest) -> tuple[svc.EventFilters, dict]:
    """All events filters, shared by the page, the JSON page endpoint and the live count.
    Default (no `f=1`): This week."""
    g = request.GET
    submitted = g.get("f") == "1"
    when = (g.get("when") or g.get("when_keep")) if submitted else "thisWeek"
    when = when if when in ALL_WHEN else None
    types = _uniq(g.getlist("type"), FILTER_EVENT_TYPES)
    price = _uniq(g.getlist("price"), ("free", "paid"))
    areas = _uniq(g.getlist("area"), ALL_AREAS)
    f = svc.EventFilters(when=when, free="free" in price, paid="paid" in price, types=tuple(types), areas=tuple(areas))
    return f, {"when": when or "", "types": types, "price": price, "areas": areas}


def _canon(state: dict) -> str:
    q: list[tuple[str, str]] = [("f", "1")]
    if state["when"]:
        q.append(("when", state["when"]))
    q += [("type", t) for t in state["types"]] + [("price", p) for p in state["price"]] + [("area", a) for a in state["areas"]]
    return urlencode(q)


def _page_url(state: dict, page: int, uid: str) -> str:
    return f"/events/all/page?{_canon(state)}&page={page}&uid={uid}"


def _cards_html(request: HttpRequest, cards: list[Card], uid: str) -> str:
    return render_to_string("events/_cards.html", {"cards": cards, "uid": uid}, request=request)


def all_events(request: HttpRequest) -> HttpResponse:
    me = request.user
    if _fail(request):
        return render(request, "events/all.html", {"failed": True})
    f, state = _all_filters(request)
    events = svc.filter_events(me, f)
    first = [_card(me, e) for e in events[:PAGE_SIZE]]
    more = len(events) > PAGE_SIZE
    return render(request, "events/all.html", {
        "st": state, "count": len(events), "cards": first,
        "m_next": _page_url(state, 2, "m") if more else "",
        "d_next": _page_url(state, 2, "d") if more else "",
        "alert_on": svc.has_event_alert(me, f),
        "row_types": ["Music", "Sports", "Academic"],
        "keep_types": [t for t in state["types"] if t not in ("Music", "Sports", "Academic")],
        "keep_price": [p for p in state["price"] if p != "free"],
        "sheet_when": [("tonight", "Tonight"), ("thisWeek", "This week"), ("weekend", "Weekend")],
        "rail_when": [("thisWeek", "This week"), ("weekend", "This weekend"), ("nextWeek", "Next week")],
        "types": FILTER_EVENT_TYPES, "rail_areas": ALL_AREAS,
    })


def all_page(request: HttpRequest) -> HttpResponse:
    """JSON page for the infinite list: {"html", "next"}."""
    if _fail(request):
        return JsonResponse({"ok": False, "error": "Couldn’t load events."}, status=503)
    me = request.user
    f, state = _all_filters(request)
    try:
        page = max(1, int(request.GET.get("page", "1")))
    except ValueError:
        page = 1
    uid = request.GET.get("uid", "m")
    uid = uid if uid in ("m", "d") else "m"
    events = svc.filter_events(me, f)
    chunk = events[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
    nxt = _page_url(state, page + 1, uid) if len(events) > page * PAGE_SIZE else ""
    return JsonResponse({"ok": True, "html": _cards_html(request, [_card(me, e) for e in chunk], uid), "next": nxt})


def count(request: HttpRequest) -> HttpResponse:
    """Live count for the filter sheet's "Show {n} events"."""
    if _fail(request):
        return JsonResponse({"ok": False}, status=503)
    f, _ = _all_filters(request)
    return JsonResponse({"ok": True, "count": len(svc.filter_events(request.user, f))})


@require_POST
def alert(request: HttpRequest) -> HttpResponse:
    """'Alert me to new matches' switch: on saves the current filter set."""
    f, _ = _all_filters_from(request.POST)
    on = request.POST.get("on") == "1"
    svc.set_event_alert(request.user, f, on)
    return done(request, toast="We’ll let you know when new events match." if on else None, on=on)


def _all_filters_from(data) -> tuple[svc.EventFilters, dict]:
    return _all_filters(SimpleNamespace(GET=data))  # type: ignore[arg-type]


# ---------------------------------------------------------------- /events/<id>

def detail(request: HttpRequest, event_id: str) -> HttpResponse:
    me = request.user
    ev = Event.objects.select_related("host_club", "host_user").filter(pk=event_id).first()
    if ev is None or not svc.can_see(me, ev) or (ev.host_user_id and ev.host_user_id in blocked_ids(me)):
        return render(request, "events/unavailable.html", status=404)
    state = svc.rsvp_state(me, ev)
    fr = svc.friends_going(me, ev)
    host = svc.is_host(me, ev)
    if ev.host_club_id:
        host_href = f"/clubs/{ev.host_club_id}"
    else:
        host_href = "/profile" if ev.host_user_id == me.pk else f"/u/{ev.host_user_id}"
    return render(request, "events/detail.html", {
        "ev": ev, "state": state, "friends": fr, "faces": fr[:2], "others": max(0, ev.going_count - len(fr)),
        "going_text": svc.friends_count_line(len(fr), ev.going_count),
        "when": svc.detail_when(ev), "where": svc.where_text(ev), "price": svc.price_line(ev),
        "interested": svc.is_interested(me, ev), "comments": list(ev.comments.select_related("author_user", "author_club")),
        "is_host": host, "officer_only": host and state != "host",
        "rsvps": svc.rsvp_list(ev) if host else [],
        "host_obj": ev.host_club or ev.host_user, "host_href": host_href,
        "host_verified": ev.host_club.verified if ev.host_club_id else True,
    })


# ---------------------------------------------------------------- /events/new

def _when_options() -> list[tuple[str, str]]:
    return [
        ("tonight", svc.tonight_label()), ("tomorrow", "Tomorrow 7pm"), ("saturday", "This Saturday 9am"),
        ("custom", "Pick a date and time…"),
    ]


def _new_context(request: HttpRequest, v: dict, errors: dict[str, str]) -> dict:
    me = request.user
    clubs = list(officer_clubs(me))
    picked = set(v.get("invite_user", [])) | set(v.get("invite_club", []))
    return {
        "v": v, "errors": errors, "officer_clubs": clubs, "types": CREATE_EVENT_TYPES,
        "when_options": _when_options(), "places": EVENT_PLACES,
        "connections": list(friends(me).order_by("name")), "my_clubs": list(my_clubs(me)),
        "invite_n": len(picked),
        "is_club_host": bool(v.get("host")),
    }


def new(request: HttpRequest) -> HttpResponse:
    me = request.user
    clubs = {c.pk: c for c in officer_clubs(me)}
    if request.method != "POST":
        host = request.GET.get("host", "")
        v = {"host": host if host in clubs else "", "type": "Social", "when": "tonight", "where": EVENT_PLACES[0],
             "visibility": "public", "invite_user": [], "invite_club": []}
        return render(request, "events/new.html", _new_context(request, v, {}))

    p = request.POST
    v = {k: p.get(k, "").strip() for k in ("host", "title", "type", "when", "start", "end", "where", "where_other",
                                            "description", "price", "capacity", "visibility")}
    v["type"] = v["type"] if v["type"] in CREATE_EVENT_TYPES else "Social"
    v["when"] = v["when"] if v["when"] in ("tonight", "tomorrow", "saturday", "custom") else "tonight"
    v["visibility"] = "invite" if v["visibility"] == "invite" else "public"
    friend_ids = set(friends(me).values_list("pk", flat=True))
    club_ids = set(my_clubs(me).values_list("pk", flat=True))
    v["invite_user"] = _uniq(p.getlist("invite_user"), friend_ids)
    v["invite_club"] = _uniq(p.getlist("invite_club"), club_ids)

    errors: dict[str, str] = {}
    if v["host"] and v["host"] not in clubs:
        errors["host"] = "You can only post events for clubs you run."
    start, end = svc.parse_when_choice(v["when"], v["start"], v["end"])
    place = v["where_other"] if v["where"] == "other" else (v["where"] if v["where"] in EVENT_PLACES else "")
    flyer = request.FILES.get("flyer")
    if flyer is not None and (not (flyer.content_type or "").startswith("image/") or flyer.size > 5 * 1024 * 1024):
        errors["flyer"] = "Images can be up to 5 MB."
    data = svc.NewEvent(
        title=v["title"], type=v["type"], start=start, end=end, place=place, description=v["description"],
        price=v["price"], capacity=v["capacity"], invite_only=v["visibility"] == "invite", host_club_id=v["host"],
        invited_user_ids=tuple(v["invite_user"]), invited_club_ids=tuple(v["invite_club"]), flyer=flyer,
    )
    errors.update(svc.validate_event(data))
    if not errors:
        try:
            ev = svc.create_event(me, data)
        except ServiceError as e:
            errors["form"] = str(e)
        else:
            svc.notify_event_alerts(ev, me)
            return done(request, toast="Event published", redirect=f"/events/{ev.pk}")
    if "form" in errors:
        messages.error(request, errors["form"])
    return render(request, "events/new.html", _new_context(request, v, errors))


urlpatterns = [
    path("events", overview, name="events"),
    path("events/all", all_events, name="events_all"),
    path("events/all/page", all_page, name="events_all_page"),
    path("events/count", count, name="events_count"),
    path("events/alert", alert, name="events_alert"),
    path("events/new", new, name="event_new"),
    path("events/<str:event_id>", detail, name="event_detail"),
]
