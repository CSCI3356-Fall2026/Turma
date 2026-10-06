import calendar as pycal
from datetime import timedelta

from django.contrib import messages
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, UpdateView

from .context_processors import current_student
from .forms import (AnnouncementForm, ClubForm, CommentForm, EventForm, InterestsForm, ListingForm,
                    MessageForm, NewChatForm, PostForm, ProfileForm, SettingsForm, YearMajorForm)
from .models import (Club, Connection, Event, Listing, Membership, Message, Notification,
                     NotificationSettings, Post, Student, Thread)


# Helpers ------------------------------------------------------------------

def get_me():
    me = current_student()
    if me is None:
        raise Http404("No current student. Run `python manage.py migrate` to load the demo data.")
    return me


def go_back(request, default="home"):
    """Redirect to ?next= or the page the form was posted from (replaces the JS router)."""
    url = request.POST.get("next") or request.GET.get("next") or request.META.get("HTTP_REFERER")
    if url and url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}):
        return redirect(url)
    return redirect(default)


def upcoming():
    return Event.objects.filter(starts_at__gte=timezone.now() - timedelta(hours=3))


def week_bounds(when):
    """Return (start, end) datetimes for 'tonight', 'week', 'weekend' or 'next'."""
    now = timezone.localtime()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if when == "tonight":
        return now - timedelta(hours=3), today + timedelta(days=1, hours=4)
    if when == "weekend":
        sat = today + timedelta(days=(5 - today.weekday()) % 7)
        if today.weekday() == 6:
            sat = today - timedelta(days=1)
        return max(now, sat), sat + timedelta(days=2)
    if when == "next":
        monday = today + timedelta(days=7 - today.weekday())
        return monday, monday + timedelta(days=7)
    return now - timedelta(hours=3), today + timedelta(days=7)


def month_grid(year, month, marked_days, selected=None):
    """Weeks of (date, css-class) for the little calendar card."""
    today = timezone.localdate()
    weeks = []
    for week in pycal.Calendar(firstweekday=0).monthdatescalendar(year, month):
        row = []
        for d in week:
            cls = []
            if d.month != month:
                cls.append("mute")
            elif d == (selected or today):
                cls.append("on")
            if d in marked_days and d.month == month:
                cls.append("ev")
            row.append((d, " ".join(cls)))
        weeks.append(row)
    return weeks


def my_calendar_events(me):
    """Events you RSVP'd to plus events hosted by your clubs."""
    return (upcoming().filter(Q(attendees=me) | Q(club__membership__student=me) | Q(host=me))
            .distinct().select_related("club"))


class MeMixin:
    """Gives class-based views access to the current student."""
    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        if "me" in self.form_class.__init__.__code__.co_varnames:
            kwargs["me"] = get_me()
        return kwargs


# Home ---------------------------------------------------------------------

def home(request):
    me = get_me()
    tab = request.GET.get("tab", "all")
    when = request.GET.get("when", "")
    free = request.GET.get("free") == "1"
    interest_ids = request.GET.getlist("interest")

    friends = me.connections()
    my_clubs = me.clubs.all()

    events = upcoming()
    if when:
        start, end = week_bounds(when)
        events = events.filter(starts_at__range=(start, end))
    if free:
        events = events.filter(price=0)

    posts = Post.objects.select_related("author", "club", "event")
    if interest_ids:
        posts = posts.filter(interests__in=interest_ids).distinct()

    if tab == "friends":
        posts = posts.filter(Q(author__in=friends) | Q(club__in=my_clubs) | Q(author=me)).distinct()
        events = events.filter(Q(attendees__in=friends) | Q(club__in=my_clubs)).distinct()
    elif tab == "suggested":
        posts = posts.filter(club__isnull=False).exclude(club__in=my_clubs)
        events = events.exclude(club__in=my_clubs)

    tonight = events[:2]
    return render(request, "turma/home.html", {
        "tab": tab,
        "posts": posts[:20],
        "tonight": tonight,
        "when": when,
        "free": free,
        "interest_ids": [int(i) for i in interest_ids if i.isdigit()],
        "all_interests": me.interests.model.objects.all(),
        "my_club_ids": set(my_clubs.values_list("id", flat=True)),
        "liked_ids": set(me.liked_posts.values_list("id", flat=True)),
        "trending": upcoming().order_by("-base_going")[:3],
        "market_near": Listing.objects.filter(sold=False).exclude(seller=me)[:2],
        "my_club_count": my_clubs.count(),
    })


# New post (modeled on the blog's CreateView / UpdateView / DeleteView)
class PostCreateView(MeMixin, SuccessMessageMixin, CreateView):
    model = Post
    form_class = PostForm
    template_name = "turma/post_form.html"
    success_url = reverse_lazy("home")
    success_message = "Posted to your feed"

    def form_valid(self, form):
        form.instance.author = get_me()
        return super().form_valid(form)


class PostUpdateView(MeMixin, SuccessMessageMixin, UpdateView):
    model = Post
    form_class = PostForm
    template_name = "turma/post_form.html"
    success_url = reverse_lazy("home")
    success_message = "Post updated"

    def get_queryset(self):
        return Post.objects.filter(author=get_me())


class PostDeleteView(DeleteView):
    model = Post
    template_name = "turma/confirm_delete.html"
    success_url = reverse_lazy("home")

    def get_queryset(self):
        return Post.objects.filter(author=get_me())

    def form_valid(self, form):
        messages.success(self.request, "Post deleted")
        return super().form_valid(form)


@require_POST
def post_like(request, pk):
    me, post = get_me(), get_object_or_404(Post, pk=pk)
    if post.likes.filter(pk=me.pk).exists():
        post.likes.remove(me)
    else:
        post.likes.add(me)
    return go_back(request)


# Events -------------------------------------------------------------------

def events(request):
    me = get_me()
    when = request.GET.get("when", "week")
    start, end = week_bounds("weekend" if when == "weekend" else "week")
    week = upcoming().filter(starts_at__range=(start, end)).select_related("club")
    if when == "free":
        week = upcoming().filter(price=0)
    mine = my_calendar_events(me)
    today = timezone.localdate()
    return render(request, "turma/events.html", {
        "when": when,
        "week": week[:6],
        "featured": week.first(),
        "my_events": upcoming().filter(attendees=me)[:3],
        "going_ids": set(me.rsvps.values_list("id", flat=True)),
        "cal_weeks": month_grid(today.year, today.month, {timezone.localtime(e.starts_at).date() for e in mine}),
        "cal_title": today.strftime("%B"),
    })


def events_all(request):
    """'View more events' – a filterable list. 'Show more' replaces the old infinite scroll."""
    me = get_me()
    qs = upcoming().select_related("club")
    whens = request.GET.getlist("when")
    if whens:
        q = Q()
        for w in whens:
            s, e = week_bounds(w)
            q |= Q(starts_at__range=(s, e))
        qs = qs.filter(q)
    cats = request.GET.getlist("category")
    if cats:
        qs = qs.filter(category__in=cats)
    prices = request.GET.getlist("price")
    if prices == ["free"]:
        qs = qs.filter(price=0)
    elif prices == ["paid"]:
        qs = qs.filter(price__gt=0)
    areas = request.GET.getlist("area")
    if areas:
        qs = qs.filter(area__in=areas)

    try:
        limit = max(6, int(request.GET.get("limit", 6)))
    except ValueError:
        limit = 6
    total = qs.count()
    return render(request, "turma/events_all.html", {
        "events": qs[:limit],
        "total": total,
        "more": limit + 6 if total > limit else None,
        "going_ids": set(me.rsvps.values_list("id", flat=True)),
        "sel": {"when": whens, "category": cats, "price": prices, "area": areas},
        "filters": [
            ("When", "when", [("week", "This week"), ("weekend", "This weekend"), ("next", "Next week")]),
            ("Type", "category", Event.CATEGORIES),
            ("Price", "price", [("free", "Free"), ("paid", "Paid")]),
            ("Where", "area", Event._meta.get_field("area").choices),
        ],
    })


def event_detail(request, pk):
    me = get_me()
    event = get_object_or_404(Event.objects.select_related("club", "host"), pk=pk)
    friends_going = event.attendees.filter(id__in=me.connections())
    return render(request, "turma/event_detail.html", {
        "event": event,
        "going": event.attendees.filter(pk=me.pk).exists(),
        "friends_going": friends_going,
        "comment_form": CommentForm(),
        "can_edit": event.host_id == me.id,
    })


@require_POST
def event_rsvp(request, pk):
    me, event = get_me(), get_object_or_404(Event, pk=pk)
    if event.attendees.filter(pk=me.pk).exists():
        event.attendees.remove(me)
        messages.info(request, "RSVP removed")
    else:
        event.attendees.add(me)
        messages.success(request, "You’re in! Added to your calendar")
    return go_back(request, "events")


@require_POST
def event_comment(request, pk):
    event = get_object_or_404(Event, pk=pk)
    form = CommentForm(request.POST)
    if form.is_valid():
        comment = form.save(commit=False)
        comment.event, comment.author = event, get_me()
        comment.save()
    return redirect(event)


class EventCreateView(MeMixin, SuccessMessageMixin, CreateView):
    model = Event
    form_class = EventForm
    template_name = "turma/event_form.html"
    success_message = "Event published"

    def get_initial(self):
        start = timezone.localtime().replace(hour=21, minute=0, second=0, microsecond=0)
        return {"starts_at": start, "category": "Social", "gradient": "g5", "area": "Lower", "price": 0}

    def form_valid(self, form):
        form.instance.host = get_me()
        response = super().form_valid(form)
        self.object.attendees.add(get_me())
        return response


class EventUpdateView(MeMixin, SuccessMessageMixin, UpdateView):
    model = Event
    form_class = EventForm
    template_name = "turma/event_form.html"
    success_message = "Event updated"

    def get_queryset(self):
        return Event.objects.filter(host=get_me())


class EventDeleteView(DeleteView):
    model = Event
    template_name = "turma/confirm_delete.html"
    success_url = reverse_lazy("events")

    def get_queryset(self):
        return Event.objects.filter(host=get_me())


def _ics(events, name):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Turma//BC//EN"]
    for e in events:
        end = e.ends_at or e.starts_at + timedelta(hours=2)
        utc = timezone.get_fixed_timezone(0)
        lines += ["BEGIN:VEVENT", f"UID:turma-event-{e.pk}@turma",
                  f"DTSTART:{timezone.localtime(e.starts_at, utc):%Y%m%dT%H%M%SZ}",
                  f"DTEND:{timezone.localtime(end, utc):%Y%m%dT%H%M%SZ}",
                  f"SUMMARY:{e.title}", f"LOCATION:{e.location}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    response = HttpResponse("\r\n".join(lines), content_type="text/calendar")
    response["Content-Disposition"] = f'attachment; filename="{name}.ics"'
    return response


def event_ics(request, pk):
    """'Add to calendar' – downloads an .ics file instead of needing JavaScript."""
    return _ics([get_object_or_404(Event, pk=pk)], f"turma-event-{pk}")


# Calendar -----------------------------------------------------------------

def calendar_view(request):
    me = get_me()
    show = request.GET.get("show", "all")
    events_qs = my_calendar_events(me)
    if show == "going":
        events_qs = events_qs.filter(attendees=me)
    elif show == "club":
        events_qs = events_qs.filter(club__membership__student=me).exclude(attendees=me)
    events_list = list(events_qs.distinct())
    going_ids = set(me.rsvps.values_list("id", flat=True))

    today = timezone.localdate()
    week_end = today + timedelta(days=7 - today.weekday())
    groups = {"This week": [], "Next week": [], "Later": []}
    for e in events_list:
        d = timezone.localtime(e.starts_at).date()
        key = "This week" if d < week_end else "Next week" if d < week_end + timedelta(days=7) else "Later"
        groups[key].append(e)

    return render(request, "turma/calendar.html", {
        "show": show,
        "groups": [(k, v) for k, v in groups.items() if v],
        "going_ids": going_ids,
        "cal_weeks": month_grid(today.year, today.month, {timezone.localtime(e.starts_at).date() for e in events_list}),
        "cal_title": today.strftime("%B %Y"),
    })


def calendar_ics(request):
    """'Sync to Google or Apple' – everything on your calendar as one .ics file."""
    return _ics(my_calendar_events(get_me()), "turma-calendar")


# Clubs --------------------------------------------------------------------

def clubs(request):
    me = get_me()
    tab = request.GET.get("tab", "foryou")
    category = request.GET.get("category", "")
    my_ids = set(me.clubs.values_list("id", flat=True))
    qs = Club.objects.all()
    if tab == "mine":
        qs = qs.filter(id__in=my_ids)
    elif tab == "foryou":
        qs = qs.exclude(id__in=my_ids)
    if category:
        qs = qs.filter(category=category)
    friends = me.connections()
    cards = [(c, c.members.filter(id__in=friends)[:3], c.members.filter(id__in=friends).count()) for c in qs]
    cards.sort(key=lambda t: -t[0].member_count)
    return render(request, "turma/clubs.html", {
        "tab": tab, "category": category, "cards": cards, "my_ids": my_ids,
        "my_count": len(my_ids), "categories": Club.CATEGORIES,
        "officer_clubs": Club.objects.filter(membership__student=me, membership__role="officer"),
    })


def club_detail(request, pk):
    me = get_me()
    club = get_object_or_404(Club, pk=pk)
    membership = Membership.objects.filter(club=club, student=me).first()
    friends = club.members.filter(id__in=me.connections())
    club_events = upcoming().filter(club=club)
    return render(request, "turma/club_detail.html", {
        "club": club,
        "tab": request.GET.get("tab", "posts"),
        "membership": membership,
        "is_officer": bool(membership and membership.role == "officer"),
        "friends": friends,
        "faces": club.members.all()[:4],
        "club_events": club_events,
        "going_ids": set(me.rsvps.values_list("id", flat=True)),
        "posts": club.posts.select_related("author"),
        "liked_ids": set(me.liked_posts.values_list("id", flat=True)),
        "similar": Club.objects.exclude(pk=club.pk).exclude(id__in=me.clubs.all())[:2],
        "my_ids": set(me.clubs.values_list("id", flat=True)),
    })


class ClubCreateView(SuccessMessageMixin, CreateView):
    model = Club
    form_class = ClubForm
    template_name = "turma/club_form.html"
    success_message = "%(name)s is live. You’re its first officer"

    def form_valid(self, form):
        name = form.cleaned_data["name"]
        form.instance.initials = "".join(w[0] for w in name.split() if w[0].isalnum())[:2].upper() or "CL"
        response = super().form_valid(form)
        me = get_me()
        Membership.objects.create(club=self.object, student=me, role="officer", title="Founder")
        if self.object.group_chat:
            thread = Thread.objects.create(kind="club", club=self.object)
            thread.participants.add(me)
        return response


class ClubUpdateView(SuccessMessageMixin, UpdateView):
    model = Club
    form_class = ClubForm
    template_name = "turma/club_form.html"
    success_message = "Club updated"

    def get_queryset(self):
        return Club.objects.filter(membership__student=get_me(), membership__role="officer")


@require_POST
def club_follow(request, pk):
    me, club = get_me(), get_object_or_404(Club, pk=pk)
    membership = Membership.objects.filter(club=club, student=me).first()
    if membership:
        membership.delete()
        for thread in Thread.objects.filter(club=club):
            thread.participants.remove(me)
        messages.info(request, f"You left {club.name}")
    else:
        Membership.objects.create(club=club, student=me)
        thread = Thread.objects.filter(club=club).first()
        if thread:
            thread.participants.add(me)
        messages.success(request, "Following. Their posts will show up on Home")
    return go_back(request, "clubs")


def club_message(request, pk):
    me, club = get_me(), get_object_or_404(Club, pk=pk)
    if not club.members.filter(pk=me.pk).exists():
        messages.info(request, "Follow the club to join its group chat")
        return redirect(club)
    thread, _ = Thread.objects.get_or_create(kind="club", club=club)
    thread.participants.add(me)
    return redirect(thread)


def club_officer(request, pk=None):
    me = get_me()
    officer_clubs = Club.objects.filter(membership__student=me, membership__role="officer")
    club = get_object_or_404(officer_clubs, pk=pk) if pk else officer_clubs.first()
    if club is None:
        messages.info(request, "You’re not an officer of any club yet")
        return redirect("clubs")
    form = AnnouncementForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        Post.objects.create(author=me, club=club, content=form.cleaned_data["body"], pinned=True)
        thread = Thread.objects.filter(club=club).first()
        if thread:
            Message.objects.create(thread=thread, sender=me, body=form.cleaned_data["body"])
        messages.success(request, f"Announcement sent to {club.member_count} members")
        return redirect("club-officer", pk=club.pk)
    next_event = upcoming().filter(club=club).first()
    pct = 0
    if next_event and club.member_count:
        pct = min(100, round(next_event.going_count * 100 / club.member_count))
    return render(request, "turma/club_officer.html", {
        "club": club, "officer_clubs": officer_clubs, "form": form,
        "next_event": next_event, "pct": pct, "steps": range(5), "filled": round(pct / 20),
    })


# Marketplace ---------------------------------------------------------------

def market(request, saved=False):
    me = get_me()
    qs = Listing.objects.select_related("seller").filter(sold=False)
    if saved:
        qs = me.saved_listings.all()
    areas = request.GET.getlist("area")
    if areas:
        qs = qs.filter(area__in=areas)
    cats = request.GET.getlist("category")
    if cats:
        qs = qs.filter(category__in=cats)
    max_price = request.GET.get("max", "")
    if max_price.isdigit():
        qs = qs.filter(price__lte=int(max_price))
    if request.GET.get("free") == "1":
        qs = qs.filter(price=0)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q))
    return render(request, "turma/market.html", {
        "saved": saved,
        "listings": qs,
        "featured": qs.exclude(seller=me).first(),
        "saved_ids": set(me.saved_listings.values_list("id", flat=True)),
        "saved_count": me.saved_listings.count(),
        "sel": {"area": areas, "category": cats, "max": max_price, "free": request.GET.get("free") == "1", "q": q},
        "areas": Listing._meta.get_field("area").choices,
        "categories": Listing.CATEGORIES,
    })


def listing_detail(request, pk):
    me = get_me()
    listing = get_object_or_404(Listing.objects.select_related("seller"), pk=pk)
    return render(request, "turma/listing_detail.html", {
        "listing": listing,
        "is_mine": listing.seller_id == me.id,
        "connected": me.is_connected_to(listing.seller),
        "pending": me.pending_with(listing.seller),
        "is_saved": listing.saved_by.filter(pk=me.pk).exists(),
    })


class ListingCreateView(SuccessMessageMixin, CreateView):
    model = Listing
    form_class = ListingForm
    template_name = "turma/listing_form.html"
    success_message = "Listing posted"

    def form_valid(self, form):
        form.instance.seller = get_me()
        return super().form_valid(form)


class ListingUpdateView(SuccessMessageMixin, UpdateView):
    model = Listing
    form_class = ListingForm
    template_name = "turma/listing_form.html"
    success_message = "Listing updated"

    def get_queryset(self):
        return Listing.objects.filter(seller=get_me())


class ListingDeleteView(DeleteView):
    model = Listing
    template_name = "turma/confirm_delete.html"
    success_url = reverse_lazy("market")

    def get_queryset(self):
        return Listing.objects.filter(seller=get_me())


@require_POST
def listing_save(request, pk):
    me, listing = get_me(), get_object_or_404(Listing, pk=pk)
    if listing.saved_by.filter(pk=me.pk).exists():
        listing.saved_by.remove(me)
        messages.info(request, "Removed from saved")
    else:
        listing.saved_by.add(me)
        messages.success(request, "Saved to your list")
    return go_back(request, "market")


@require_POST
def listing_sold(request, pk):
    listing = get_object_or_404(Listing, pk=pk, seller=get_me())
    listing.sold = not listing.sold
    listing.save()
    messages.success(request, "Marked as sold" if listing.sold else "Listing is available again")
    return go_back(request, "profile")


@require_POST
def listing_message(request, pk):
    """'Message seller' opens (or creates) the market thread for this listing."""
    me, listing = get_me(), get_object_or_404(Listing, pk=pk)
    if not me.is_connected_to(listing.seller):
        messages.info(request, "Connect with the seller first")
        return redirect(listing)
    thread = Thread.objects.filter(kind="market", listing=listing, participants=me).first()
    if not thread:
        thread = Thread.objects.create(kind="market", listing=listing)
        thread.participants.add(me, listing.seller)
        Message.objects.create(thread=thread, sender=me, body=f"Hi! Is the {listing.title.lower()} still available?")
        listing.inquiries += 1
        listing.save()
    messages.success(request, f"Sent. {listing.seller.first_name} usually replies in about an hour")
    return redirect(thread)


@require_POST
def report(request):
    messages.success(request, "Thanks. Our safety team will review it")
    return go_back(request)


# Messages & connections ------------------------------------------------------

def _inbox_context(me, kind):
    threads = me.threads.all()
    if kind in ("market", "club"):
        threads = threads.filter(kind=kind)
    return [(t, t.title_for(me), t.avatar_for(me), t.last_message()) for t in threads]


def messages_inbox(request):
    me = get_me()
    first = me.threads.first()
    if first and not request.GET.get("filter"):
        return thread_detail(request, first.pk)
    return render(request, "turma/messages.html", {
        "filter": request.GET.get("filter", "all"),
        "threads": _inbox_context(me, request.GET.get("filter")),
        "thread": None,
    })


def thread_detail(request, pk):
    me = get_me()
    thread = get_object_or_404(me.threads, pk=pk)
    form = MessageForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        Message.objects.create(thread=thread, sender=me, body=form.cleaned_data["body"])
        thread.updated_at = timezone.now()
        thread.save()
        return redirect(thread)
    if thread.unread:
        thread.unread = 0
        thread.save()
    other = thread.participants.exclude(pk=me.pk).first()
    return render(request, "turma/messages.html", {
        "filter": request.GET.get("filter", "all"),
        "threads": _inbox_context(me, request.GET.get("filter")),
        "thread": thread,
        "thread_title": thread.title_for(me),
        "other": other,
        "connected_since": Connection.objects.filter(accepted=True).filter(
            Q(from_student=me, to_student=other) | Q(from_student=other, to_student=me)).first() if other else None,
        "chat": thread.messages.select_related("sender"),
        "form": form,
    })


def chat_create(request):
    me = get_me()
    form = NewChatForm(request.POST or None, me=me)
    if request.method == "POST" and form.is_valid():
        people = list(form.cleaned_data["people"])
        name = form.cleaned_data["name"]
        if len(people) == 1 and not name:
            thread = Thread.objects.filter(kind="dm", participants=me).filter(participants=people[0]).first()
            if not thread:
                thread = Thread.objects.create(kind="dm")
                thread.participants.add(me, people[0])
        else:
            thread = Thread.objects.create(kind="group", name=name or ", ".join(p.first_name for p in people))
            thread.participants.add(me, *people)
        messages.success(request, "Chat started")
        return redirect(thread)
    return render(request, "turma/chat_form.html", {"form": form})


def connections(request):
    me = get_me()
    tab = request.GET.get("tab", "req")
    q = request.GET.get("q", "").strip()
    linked = set(me.connections().values_list("id", flat=True))
    pending = Connection.objects.filter(accepted=False).filter(Q(from_student=me) | Q(to_student=me))
    pending_ids = {c.from_student_id for c in pending} | {c.to_student_id for c in pending}
    suggestions = Student.objects.exclude(pk=me.pk).exclude(id__in=linked | pending_ids)
    if q:
        suggestions = suggestions.filter(first_name__icontains=q)
    return render(request, "turma/connections.html", {
        "tab": tab, "q": q,
        "received": me.received_connections.filter(accepted=False).select_related("from_student"),
        "sent": me.sent_connections.filter(accepted=False).select_related("to_student"),
        "connected": me.connections(),
        "suggestions": suggestions[:5],
    })


@require_POST
def connection_request(request, pk):
    me, other = get_me(), get_object_or_404(Student, pk=pk)
    if other != me and not me.is_connected_to(other) and not me.pending_with(other):
        Connection.objects.create(from_student=me, to_student=other)
    messages.success(request, "Connection request sent")
    return go_back(request, "connections")


@require_POST
def connection_respond(request, pk, action):
    me = get_me()
    conn = get_object_or_404(Connection, Q(to_student=me) | Q(from_student=me), pk=pk, accepted=False)
    if action == "accept" and conn.to_student == me:
        conn.accepted = True
        conn.save()
        messages.success(request, "Connected. You can message each other now")
    else:
        conn.delete()
        messages.info(request, "Request declined" if action == "decline" else "Request canceled")
    return go_back(request, "connections")


@require_POST
def connection_remove(request, pk):
    me, other = get_me(), get_object_or_404(Student, pk=pk)
    Connection.objects.filter(Q(from_student=me, to_student=other) | Q(from_student=other, to_student=me)).delete()
    messages.info(request, f"Removed {other.first_name}")
    return go_back(request, "connections")


@require_POST
def notifications_read(request):
    get_me().notifications.update(unread=False)
    return go_back(request)


# Profile ------------------------------------------------------------------

def profile(request):
    me = get_me()
    return render(request, "turma/profile.html", {
        "tab": request.GET.get("tab", "upcoming"),
        "upcoming_events": upcoming().filter(attendees=me),
        "memberships": Membership.objects.filter(student=me).select_related("club"),
        "listings": me.listings.all(),
        "active_count": me.listings.filter(sold=False).count(),
        "sold_count": me.listings.filter(sold=True).count(),
        "people": me.connections(),
        "settings": NotificationSettings.objects.get_or_create(student=me)[0],
    })


class ProfileUpdateView(SuccessMessageMixin, UpdateView):
    model = Student
    form_class = ProfileForm
    template_name = "turma/profile_form.html"
    success_url = reverse_lazy("profile")
    success_message = "Profile saved"

    def get_object(self, queryset=None):
        return get_me()


def student_detail(request, pk):
    me = get_me()
    student = get_object_or_404(Student, pk=pk)
    if student == me:
        return redirect("profile")
    return render(request, "turma/student_detail.html", {
        "student": student,
        "connected": me.is_connected_to(student),
        "pending": me.pending_with(student),
        "connection": Connection.objects.filter(accepted=True).filter(
            Q(from_student=me, to_student=student) | Q(from_student=student, to_student=me)).first(),
        "listings": student.listings.all(),
        "memberships": Membership.objects.filter(student=student).select_related("club"),
    })


def settings_view(request):
    me = get_me()
    obj, _ = NotificationSettings.objects.get_or_create(student=me)
    form = SettingsForm(request.POST or None, instance=obj)
    if request.method == "POST":
        if form.is_valid():
            form.save()
            messages.success(request, "Changes saved")
            return redirect("settings")
        messages.error(request, "Couldn’t save. Retry.")
    rows = [
        ("connection_requests", "users", "c2", "New requests to you, and when yours is accepted"),
        ("messages", "chat", "c5", "New direct messages from connections"),
        ("rsvps", "ticket", "c3", "When someone RSVPs to an event you posted"),
        ("events", "ticket", "c4", "Reminders for events you’re going to"),
        ("clubs", "users", "c3", "Announcements (1 per week max)"),
        ("market", "bag", "c2", "Inquiries about your listings"),
    ]
    return render(request, "turma/settings.html", {
        "form": form,
        "rows": [(form[name], icon, color, help) for name, icon, color, help in rows],
        "section_tab": request.GET.get("tab", "notifications"),
    })


# Search -------------------------------------------------------------------

def search(request):
    q = request.GET.get("q", "").strip()
    results = {}
    if q:
        results = {
            "events": upcoming().filter(Q(title__icontains=q) | Q(description__icontains=q) | Q(location__icontains=q)),
            "clubs": Club.objects.filter(Q(name__icontains=q) | Q(description__icontains=q)),
            "listings": Listing.objects.filter(sold=False).filter(Q(title__icontains=q) | Q(description__icontains=q)),
            "people": Student.objects.filter(Q(first_name__icontains=q) | Q(major__icontains=q)).exclude(is_current=True),
        }
    return render(request, "turma/search.html", {"q": q, "results": results,
                                                 "count": sum(r.count() for r in results.values())})


# Onboarding ---------------------------------------------------------------

def onboarding(request, step=1):
    me = get_me()
    ctx = {"step": step, "steps": range(1, 6)}
    if step == 2:
        form = YearMajorForm(request.POST or None, instance=me)
        if request.method == "POST" and form.is_valid():
            form.save()
            return redirect("onboarding", step=3)
        ctx["form"] = form
    elif step == 3:
        form = InterestsForm(request.POST or None, instance=me)
        if request.method == "POST" and form.is_valid():
            form.save()
            return redirect("onboarding", step=4)
        ctx["form"] = form
    elif step == 4:
        ctx["clubs"] = Club.objects.exclude(id__in=me.clubs.all()).order_by("-base_members")[:3]
        ctx["event"] = upcoming().exclude(attendees=me).first()
    elif step == 5:
        by = request.GET.get("by", "year")
        linked = set(me.connections().values_list("id", flat=True))
        people = Student.objects.exclude(pk=me.pk).exclude(id__in=linked)
        if by == "year":
            people = people.filter(class_year=me.class_year)
        elif by == "interest":
            people = people.filter(interests__in=me.interests.all()).distinct()
        else:
            people = people.filter(clubs__in=me.clubs.all()).distinct()
        ctx.update(by=by, people=people[:5],
                   pending_ids=set(me.sent_connections.values_list("to_student", flat=True)))
    elif step != 1:
        raise Http404
    return render(request, f"turma/onboarding_{step}.html", ctx)


def onboarding_blocked(request):
    return render(request, "turma/onboarding_blocked.html", {"step": 1, "steps": range(1, 6)})
