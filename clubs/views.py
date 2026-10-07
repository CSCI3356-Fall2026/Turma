"""Clubs pages (spec §11.6): directory, create, club page, officer dashboard, club files.

Shared club actions (follow, leave, alerts, message, chat) live in actions.py. The page-specific
POSTs (create, announce, upload, approve a join request) are here.
"""

from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.template.loader import render_to_string
from django.urls import path
from django.views.decorators.http import require_http_methods, require_POST

from accounts.services import ServiceError, relation
from core.constants import CLUB_CATEGORIES
from core.fmt import day_time, time_text
from core.http import done, is_ajax
from events import services as ev_svc

from . import services as svc
from .models import Club, JoinRequest

TABS = ("foryou", "browse", "mine")
RAIL_CATEGORIES = ["Sports", "Arts", "Service", "Academic"]  # desktop Categories card, as mocked

TOAST_SUBMITTED = "Submitted. Pending review, usually within 2 days"


# ---------------------------------------------------------------- helpers

def _club(request: HttpRequest, club_id: str) -> Club:
    club = get_object_or_404(Club, pk=club_id)
    if not svc.can_view(request.user, club):
        raise Http404
    return club


def _blank_form() -> dict:
    return {"type": "club", "name": "", "category": CLUB_CATEGORIES[0], "bio": "", "privacy": "public", "group_chat": True}


def _read_form(post) -> dict:
    return {
        "type": "group" if post.get("type") == "group" else "club",
        "name": post.get("name", "").strip()[:80],
        "category": post.get("category", ""),
        "bio": post.get("bio", "").strip()[:2000],
        "privacy": "private" if post.get("privacy") == "private" else "public",
        "group_chat": post.get("group_chat", "1") != "0",
    }


def _base(request: HttpRequest, **extra) -> dict:
    """Context every clubs page shares (desktop left rail + Create modal)."""
    ctx = {
        "categories": CLUB_CATEGORIES,
        "rail_categories": RAIL_CATEGORIES,
        "rail": "",
        "category": "",
        "f": _blank_form(),
        "errors": {},
        "create_open": False,
    }
    ctx.update(extra)
    return ctx


class _States:
    """Caches ClubState per club so a club shown in several panels is computed once."""

    def __init__(self, me):
        self.me = me
        self.cache: dict[str, svc.ClubState] = {}

    def __call__(self, club: Club) -> svc.ClubState:
        if club.pk not in self.cache:
            self.cache[club.pk] = svc.state(self.me, club)
        return self.cache[club.pk]


def _event_rows(me, events) -> list[dict]:
    rows = []
    for e in events:
        when = time_text(e.start) if ev_svc.is_within_days(e, 7) else day_time(e.start)
        rows.append({"ev": e, "state": ev_svc.rsvp_state(me, e), "when": when, "going": e.going_count})
    return rows


# ---------------------------------------------------------------- directory

def directory(request: HttpRequest, **extra) -> HttpResponse:
    me = request.user
    tab = request.GET.get("tab", "foryou")
    tab = tab if tab in TABS else "foryou"
    category = request.GET.get("category", "")
    category = category if category in CLUB_CATEGORIES else ""
    ctx = _base(
        request, tab=tab, category=category, rail="mine" if tab == "mine" else "browse",
        create_open=request.GET.get("create") == "1",
    )
    ctx.update(extra)
    if getattr(request, "fail_mode", False):
        ctx["error"] = True
        return render(request, "clubs/directory.html", ctx)

    st = _States(me)
    mine_all = list(svc.my_clubs(me))
    mine = [c for c in mine_all if c.status == "approved"]
    pending = [c for c in mine_all if c.status == "pending"]
    # Pending clubs you created but (unusually) don't belong to still show under My clubs.
    pending += [c for c in svc.pending_clubs(me) if c not in pending]
    ctx.update(
        foryou=[(c, st(c)) for c in svc.for_you(me)],
        caption=svc.interest_caption(me),
        browse=[(c, st(c)) for c in svc.directory_clubs(category)],
        mine=[(c, st(c)) for c in mine],
        pending=[(c, st(c)) for c in pending],
        mine_count=len(mine) + len(pending),
        rail_suggestions=[(s, st(s.club)) for s in svc.suggest_clubs(me, limit=3)],
    )
    return render(request, "clubs/directory.html", ctx)


# ---------------------------------------------------------------- create

@require_http_methods(["GET", "POST"])
def new(request: HttpRequest) -> HttpResponse:
    """[M] Create page. [D] the same form lives in the directory's Create modal (/clubs?create=1)."""
    if request.method == "GET":
        return render(request, "clubs/new.html", _base(request, rail="browse"))

    f = _read_form(request.POST)
    errors = svc.validate_club(name=f["name"], category=f["category"], bio=f["bio"])
    if not errors:
        try:
            svc.create_club(
                request.user, name=f["name"], type=f["type"], category=f["category"], bio=f["bio"],
                privacy=f["privacy"], group_chat=f["group_chat"],
            )
        except ServiceError as e:
            errors = {"name": str(e)}
        else:
            return done(request, toast=TOAST_SUBMITTED, redirect="/clubs?tab=mine")
    if request.POST.get("src") == "d":
        return directory(request, f=f, errors=errors, create_open=True)
    return render(request, "clubs/new.html", _base(request, rail="browse", f=f, errors=errors))


# ---------------------------------------------------------------- club page

def detail(request: HttpRequest, club_id: str) -> HttpResponse:
    me = request.user
    club = _club(request, club_id)
    st = svc.state(me, club)
    locked = club.is_private and not st.is_member
    events = [] if locked else ev_svc.upcoming_for_club(club, me)
    officer_rows = []
    for m in svc.officers(club):
        officer_rows.append({"m": m, "rel": relation(me, m.user)})
    members_total = st.member_count
    ctx = _base(
        request, rail="browse", club=club, st=st, locked=locked,
        preview=svc.members_preview(me, club, 4),
        faces=svc.members_preview(me, club, 6),
        others=max(0, members_total - 6),
        officer_rows=officer_rows,
        events=_event_rows(me, events),
        strip=_event_rows(me, events[:5]),
        posts=[] if locked else svc.club_posts(me, club),
        similar=svc.similar_clubs(me, club, 2),
        members=svc.all_members(me, club) if st.is_member else [],
        is_pending_club=club.status == "pending",
    )
    return render(request, "clubs/detail.html", ctx)


# ---------------------------------------------------------------- officer dashboard

def manage(request: HttpRequest, club_id: str) -> HttpResponse:
    me = request.user
    club = _club(request, club_id)
    if not svc.is_officer(me, club):
        return HttpResponseRedirect(f"/clubs/{club.pk}")
    ev = svc.next_event(club, me)
    nxt = None
    if ev:
        going = ev.going_count
        invited = ev.invited_count or club.member_count
        filled = svc.rsvp_progress(going, invited)
        nxt = {
            "ev": ev, "going": going, "invited": invited,
            "segments": [i < filled for i in range(5)], "attendees": ev_svc.rsvp_list(ev),
        }
    ctx = _base(
        request, rail="officer", club=club, nxt=nxt,
        available=svc.announcement_available(club),
        requests=list(club.join_requests.select_related("user").order_by("created_at")),
        invite_link=request.build_absolute_uri(f"/clubs/{club.pk}"),
    )
    return render(request, "clubs/manage.html", ctx)


def officer_tools(request: HttpRequest) -> HttpResponse:
    """Desktop 'Officer tools': your first officer club's dashboard, or a short explainer."""
    first = svc.officer_clubs(request.user).first()
    if first:
        return HttpResponseRedirect(f"/clubs/{first.pk}/manage")
    return render(request, "clubs/officer_none.html", _base(request, rail="officer"))


@require_POST
def announce(request: HttpRequest, club_id: str) -> HttpResponse:
    club = _club(request, club_id)
    try:
        n = svc.announce(request.user, club, request.POST.get("text", ""))
    except ServiceError as e:
        return done(request, error=str(e))
    replace = {
        f"#{p}-announce": render_to_string(
            "clubs/_announce.html", {"club": club, "available": svc.announcement_available(club), "p": p}, request=request,
        )
        for p in ("m", "d")
    }
    return done(request, toast=f"Announcement sent to {n} members", redirect=None if is_ajax(request) else f"/clubs/{club.pk}/manage", replace=replace)


@require_POST
def approve_request(request: HttpRequest, club_id: str, request_id: int) -> HttpResponse:
    club = _club(request, club_id)
    req = get_object_or_404(JoinRequest, pk=request_id, club=club)
    name = req.user.name
    try:
        svc.approve_join_request(request.user, req)
    except ServiceError as e:
        return done(request, error=str(e))
    return done(request, toast=f"{name} joined {club.name}", reload=True)


# ---------------------------------------------------------------- files

@require_http_methods(["GET", "POST"])
def files(request: HttpRequest, club_id: str) -> HttpResponse:
    club = _club(request, club_id)
    me = request.user
    if request.method == "POST":
        upload = request.FILES.get("file")
        if not upload:
            return done(request, error="Choose a file to upload.", redirect=f"/clubs/{club.pk}/files")
        try:
            svc.add_file(me, club, upload)
        except ServiceError as e:
            return done(request, error=str(e), redirect=f"/clubs/{club.pk}/files")
        return done(request, toast="File uploaded", redirect=f"/clubs/{club.pk}/files")
    ctx = _base(
        request, rail="browse", club=club, officer=svc.is_officer(me, club),
        error=getattr(request, "fail_mode", False),
        files=list(club.files.select_related("uploaded_by")),
    )
    return render(request, "clubs/files.html", ctx)


urlpatterns = [
    path("clubs", directory, name="clubs"),
    path("clubs/new", new, name="club_new"),
    path("clubs/officer", officer_tools, name="officer_tools"),
    path("clubs/<str:club_id>", detail, name="club"),
    path("clubs/<str:club_id>/manage", manage, name="club_manage"),
    path("clubs/<str:club_id>/announce", announce, name="club_announce"),
    path("clubs/<str:club_id>/requests/<int:request_id>/approve", approve_request, name="club_approve_request"),
    path("clubs/<str:club_id>/files", files, name="club_files"),
]
