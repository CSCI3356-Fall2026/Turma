"""Events backend: CRUD permissions, validation, visibility, filters, RSVP + waitlist, profile data,
club-hosting hook and the POST actions."""

from datetime import datetime, timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from accounts import services as accounts
from accounts.models import Connection, EmailLog, User
from core import clock
from core.clock import ET
from events import services as svc
from events.hosting import HostOption, NullClubDirectory, directory
from events.models import RSVP, Event, WaitlistEntry

FETCH = {"HTTP_X_REQUESTED_WITH": "fetch"}
FAKE_DIRECTORY = "events.tests.FakeClubDirectory"


class FakeClubDirectory:
    """Stands in for the clubs feature: club c_run (officer: officer, member: member) and group
    g_study (created by creator)."""

    def postable_hosts(self, user):
        hosts = []
        if user.username == "officer@bc.edu":
            hosts.append(HostOption("c_run", "Running Club", "club"))
        if user.username == "creator@bc.edu":
            hosts.append(HostOption("g_study", "Study Group", "group"))
        return hosts

    def can_post_for(self, user, club_id):
        return any(h.id == club_id for h in self.postable_hosts(user))

    def club_name(self, club_id):
        return {"c_run": "Running Club", "g_study": "Study Group"}.get(club_id, "")

    def member_club_ids(self, user):
        return {"c_run"} if user.username == "member@bc.edu" else set()


def student(key, name=None):
    name = name or f"{key.title()} S."
    return User.objects.create_user(username=f"{key}@bc.edu", email=f"{key}@bc.edu", name=name,
        initials=name[0], class_year="2028", major="Computer Science",
        interests=["Running", "Coding", "Music"], onboarding_complete=True)


def later(days=1, hour=19):
    base = clock.now().astimezone(ET) + timedelta(days=days)
    return base.replace(hour=hour, minute=0, second=0, microsecond=0)


def make(creator, **kw):
    start = kw.pop("start", later())
    fields = dict(title="Study night", location="O'Neill Library", interest_tags=["Coding"],
                  start=start, end=start + timedelta(hours=2))
    fields.update(kw)
    return Event.objects.create(created_by=creator, **fields)


def form(**kw):
    start = later(2)
    data = {"title": "Pickup soccer", "location": "Shea Field", "tags": ["Sports", "Fitness"],
            "start": start.strftime("%Y-%m-%dT%H:%M"),
            "end": (start + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
            "price": "0", "capacity": "", "visibility": "public"}
    data.update(kw)
    return data


class EventTestBase(TestCase):
    def setUp(self):
        clock.reset()
        self.host = student("host")
        self.me = student("me")
        self.friend = student("friend")
        self.stranger = student("stranger")
        Connection.objects.create(from_user=self.host, to_user=self.friend, status="accepted")

    def tearDown(self):
        clock.reset()


class ValidationTests(EventTestBase):
    def test_valid_input_creates_event(self):
        data = svc.EventInput(title=" Run ", location="Gasson", interest_tags=["Running", "Running"],
                              start=later(), end=later() + timedelta(hours=1))
        ev = svc.create_event(self.host, data)
        self.assertEqual(ev.title, "Run")
        self.assertEqual(ev.interest_tags, ["Running"])
        self.assertEqual(ev.created_by, self.host)
        self.assertIsNone(ev.host_club_id)

    def test_field_errors(self):
        data = svc.EventInput(start=later(), end=later() - timedelta(hours=1), interest_tags=[],
                              capacity=0, price=Decimal("-1"))
        errors = svc.validate_event(self.host, data)
        for key in ("title", "location", "end", "interest_tags", "capacity", "price"):
            self.assertIn(key, errors)

    def test_tags_limited_to_three_profile_interests(self):
        base = dict(title="x", location="y", start=later(), end=later() + timedelta(hours=1))
        four = svc.EventInput(**base, interest_tags=["Running", "Coding", "Music", "Art"])
        self.assertIn("up to 3", svc.validate_event(self.host, four)["interest_tags"])
        unknown = svc.EventInput(**base, interest_tags=["Running", "Basket weaving"])
        self.assertIn("interest list", svc.validate_event(self.host, unknown)["interest_tags"])

    def test_start_must_be_future_on_create(self):
        data = svc.EventInput(title="x", location="y", interest_tags=["Art"],
                              start=clock.now() - timedelta(hours=1), end=clock.now() + timedelta(hours=1))
        self.assertIn("start", svc.validate_event(self.host, data))

    def test_members_visibility_needs_a_host_club(self):
        data = svc.EventInput(title="x", location="y", interest_tags=["Art"], start=later(),
                              end=later() + timedelta(hours=1), visibility="members")
        self.assertIn("visibility", svc.validate_event(self.host, data))


class PermissionTests(EventTestBase):
    def test_only_creator_manages_personal_event(self):
        ev = make(self.host)
        self.assertTrue(svc.can_manage(self.host, ev))
        self.assertFalse(svc.can_manage(self.me, ev))
        with self.assertRaises(accounts.ServiceError):
            svc.delete_event(self.me, ev)
        with self.assertRaises(accounts.ServiceError):
            svc.update_event(self.me, ev, svc.EventInput())

    @override_settings(EVENTS_CLUB_DIRECTORY=None)
    def test_null_directory_rejects_club_hosting(self):
        self.assertIsInstance(directory(), NullClubDirectory)
        data = svc.EventInput(title="x", location="y", interest_tags=["Art"], start=later(),
                              end=later() + timedelta(hours=1), host_club_id="c_run")
        with self.assertRaises(svc.EventValidationError) as cm:
            svc.create_event(self.host, data)
        self.assertIn("host_club_id", cm.exception.errors)

    @override_settings(EVENTS_CLUB_DIRECTORY=FAKE_DIRECTORY)
    def test_club_officer_and_group_creator_post_for_their_host(self):
        officer, creator, member = student("officer"), student("creator"), student("member")
        base = dict(title="x", location="y", interest_tags=["Running"], start=later(), end=later() + timedelta(hours=1))
        club_ev = svc.create_event(officer, svc.EventInput(**base, host_club_id="c_run"))
        group_ev = svc.create_event(creator, svc.EventInput(**base, host_club_id="g_study"))
        self.assertEqual(svc.host_name(club_ev), "Running Club")
        self.assertEqual(svc.host_name(group_ev), "Study Group")
        with self.assertRaises(svc.EventValidationError):
            svc.create_event(member, svc.EventInput(**base, host_club_id="c_run"))
        with self.assertRaises(svc.EventValidationError):
            svc.create_event(officer, svc.EventInput(**base, host_club_id="g_study"))

    @override_settings(EVENTS_CLUB_DIRECTORY=FAKE_DIRECTORY)
    def test_other_club_officers_can_manage_club_events(self):
        officer = student("officer")
        ev = make(self.host, host_club_id="c_run")  # created by someone else, posted under the club
        self.assertTrue(svc.can_manage(officer, ev))
        self.assertIn(ev, svc.hosted_events(officer))
        data = svc.EventInput(**{f: getattr(ev, f) for f in svc.EVENT_FIELDS})
        data.title = "Renamed"
        svc.update_event(officer, ev, data)
        self.assertEqual(Event.objects.get(pk=ev.pk).title, "Renamed")
        data.host_club_id = None
        with self.assertRaises(svc.EventValidationError):  # only the creator can make it personal
            svc.update_event(officer, ev, data)
        svc.delete_event(officer, ev)
        self.assertFalse(Event.objects.filter(pk=ev.pk).exists())


class VisibilityTests(EventTestBase):
    def test_public_connections_and_blocked(self):
        public = make(self.host)
        private = make(self.host, visibility="connections")
        self.assertEqual(set(svc.visible_events(self.friend)), {public, private})
        self.assertEqual(set(svc.visible_events(self.me)), {public})
        self.assertEqual(set(svc.visible_events(self.host)), {public, private})
        accounts.block(self.me, self.host)
        self.assertEqual(list(svc.visible_events(self.me)), [])
        self.assertFalse(svc.can_see(self.me, public))

    def test_event_page_has_a_back_link_on_desktop_too(self):
        self.client.force_login(self.me)
        r = self.client.get(f"/events/{make(self.host).pk}")
        self.assertContains(r, 'class="btn sm ghost" style="align-self:flex-start" href="/events" data-back')

    def test_past_events_drop_out_of_upcoming(self):
        ev = make(self.host, start=later(0, 0) - timedelta(days=2))
        self.assertNotIn(ev, svc.visible_events(self.me))
        self.assertIn(ev, svc.visible_events(self.me, upcoming_only=False))

    @override_settings(EVENTS_CLUB_DIRECTORY=FAKE_DIRECTORY)
    def test_members_only_events(self):
        member, officer = student("member"), student("officer")
        ev = make(officer, host_club_id="c_run", visibility="members")
        self.assertTrue(svc.can_see(member, ev))
        self.assertTrue(svc.can_see(officer, ev))
        self.assertFalse(svc.can_see(self.me, ev))
        self.assertEqual(svc.events_for_club(member, "c_run"), [ev])


class RsvpTests(EventTestBase):
    def test_rsvp_is_idempotent_and_counted(self):
        ev = make(self.host)
        self.assertEqual(svc.rsvp(self.me, ev), "going")
        self.assertEqual(svc.rsvp(self.me, ev), "going")
        self.assertEqual(ev.rsvps.count(), 1)
        self.assertEqual(svc.rsvp_state(self.me, ev), "going")
        self.assertEqual(svc.rsvp_state(self.host, ev), "host")
        self.assertEqual(svc.visible_events(self.me).get(pk=ev.pk).going, 1)

    def test_capacity_waitlist_and_promotion(self):
        ev = make(self.host, capacity=1)
        self.assertEqual(svc.rsvp(self.me, ev), "going")
        self.assertEqual(svc.rsvp(self.friend, ev), "waitlist")
        self.assertEqual(svc.rsvp(self.stranger, ev), "waitlist")
        self.assertEqual(svc.waitlist_position(self.stranger, ev), 2)
        self.assertEqual(svc.card(self.friend, ev).waitlist_position, 1)
        self.assertEqual(svc.rsvp_state(student("late"), ev), "full")
        promoted = svc.cancel_rsvp(self.me, ev)
        self.assertEqual(promoted, self.friend)
        self.assertTrue(svc.is_going(self.friend, ev))
        notice = self.friend.notifications.get(kind="event_promoted")
        self.assertEqual(notice.href, f"/events/{ev.pk}")
        self.assertFalse(self.stranger.notifications.exists())
        self.assertEqual(svc.waitlist_position(self.stranger, ev), 1)
        self.assertIsNone(svc.cancel_rsvp(self.stranger, ev))  # leaving the waitlist promotes nobody
        self.assertFalse(WaitlistEntry.objects.filter(event=ev).exists())

    def test_host_notified_of_rsvps(self):
        ev = make(self.host, capacity=1)
        svc.rsvp(self.me, ev)
        going = self.host.notifications.get(kind="event_rsvp", actor=self.me)
        self.assertEqual(going.text, f"{self.me.name} is going to {ev.title}")
        self.assertEqual(going.href, f"/events/{ev.pk}")
        self.assertEqual(going.meta, "Events")
        svc.rsvp(self.friend, ev)  # full: waitlist
        waiting = self.host.notifications.get(kind="event_rsvp", actor=self.friend)
        self.assertEqual(waiting.text, f"{self.friend.name} joined the waitlist for {ev.title}")
        svc.rsvp(self.me, ev)  # repeating an RSVP doesn't notify again
        self.assertEqual(self.host.notifications.filter(kind="event_rsvp").count(), 2)
        self.assertFalse(self.me.notifications.filter(kind="event_rsvp").exists())

    def test_host_rsvp_notification_respects_channel(self):
        self.host.notify_events = "email"
        self.host.save(update_fields=["notify_events"])
        with self.captureOnCommitCallbacks(execute=True):
            svc.rsvp(self.me, make(self.host))
        self.assertFalse(self.host.notifications.filter(kind="event_rsvp").exists())
        self.assertTrue(EmailLog.objects.filter(to=self.host.email, subject__contains="is going to").exists())

    def test_capacity_edits(self):
        ev = make(self.host, capacity=1)
        svc.rsvp(self.me, ev)
        svc.rsvp(self.friend, ev)
        data = svc.EventInput(**{f: getattr(ev, f) for f in svc.EVENT_FIELDS})
        data.capacity = 3
        _, promoted = svc.update_event(self.host, ev, data)
        self.assertEqual(promoted, [self.friend])
        self.assertTrue(self.friend.notifications.filter(kind="event_promoted").exists())
        svc.rsvp(self.stranger, ev)
        data.capacity = 2
        with self.assertRaises(svc.EventValidationError) as cm:
            svc.update_event(self.host, ev, data)
        self.assertIn("capacity", cm.exception.errors)

    def test_refusals(self):
        ev = make(self.host)
        with self.assertRaises(accounts.ServiceError):
            svc.rsvp(self.host, ev)
        private = make(self.host, visibility="connections")
        with self.assertRaises(accounts.ServiceError):
            svc.rsvp(self.me, private)
        clock.advance(timedelta(days=3))
        with self.assertRaises(accounts.ServiceError):
            svc.rsvp(self.me, ev)
        self.assertEqual(svc.rsvp_state(self.me, ev), "past")

    def test_friends_going_and_attendees_respect_blocks(self):
        ev = make(self.stranger)
        Connection.objects.create(from_user=self.me, to_user=self.friend, status="accepted")
        svc.rsvp(self.friend, ev)
        svc.rsvp(self.host, ev)
        self.assertEqual(svc.friends_going(self.me, ev), [self.friend])
        accounts.block(self.me, self.host)
        self.assertEqual(svc.attendees(self.me, ev), [self.friend])

    def test_account_deletion_promotes_waitlist(self):
        ev = make(self.host, capacity=1)
        svc.rsvp(self.me, ev)
        svc.rsvp(self.friend, ev)
        accounts.delete_user_account(self.me)
        self.assertTrue(svc.is_going(self.friend, ev))
        self.assertTrue(self.friend.notifications.filter(kind="event_promoted").exists())

    def test_deleting_creator_removes_their_events(self):
        ev = make(self.host)
        accounts.delete_user_account(self.host)
        self.assertFalse(Event.objects.filter(pk=ev.pk).exists())


class FilterTests(EventTestBase):
    def setUp(self):
        super().setUp()
        # Demo clock: Friday Oct 17, 2025, 5:30pm ET.
        def at(day, hour):
            return datetime(2025, 10, day, hour, tzinfo=ET)
        self.tonight = make(self.host, title="Open mic", start=at(17, 20), interest_tags=["Music"], location="Stokes")
        self.saturday = make(self.host, title="Long run", start=at(18, 9), interest_tags=["Running"], price=Decimal("5"))
        self.next_week = make(self.host, title="Hack night", start=at(22, 18), interest_tags=["Coding", "AI"], capacity=1)
        self.later = make(self.host, title="Pottery", start=at(30, 18), interest_tags=["Art"])
        svc.rsvp(self.friend, self.next_week)

    def run_filter(self, **params):
        return [e.title for e in svc.filter_events(self.me, svc.EventFilters.from_querydict(params))]

    def test_when(self):
        self.assertEqual(self.run_filter(when="today"), ["Open mic"])
        self.assertEqual(self.run_filter(when="weekend"), ["Open mic", "Long run"])
        self.assertEqual(self.run_filter(when="this_week"), ["Open mic", "Long run"])
        self.assertEqual(self.run_filter(when="next_week"), ["Hack night"])
        self.assertEqual(self.run_filter(**{"from": "2025-10-20", "to": "2025-10-25"}), ["Hack night"])

    def test_tags_price_text_spots_and_mine(self):
        self.assertEqual(self.run_filter(interest=["AI", "Art"]), ["Hack night", "Pottery"])
        self.assertEqual(self.run_filter(for_me="1"), ["Open mic", "Long run", "Hack night"])
        self.assertEqual(self.run_filter(price="paid"), ["Long run"])
        self.assertEqual(len(self.run_filter(price="free")), 3)
        self.assertEqual(self.run_filter(q="stokes"), ["Open mic"])
        self.assertNotIn("Hack night", self.run_filter(spots="1"))
        svc.rsvp(self.me, self.later)
        self.assertEqual(self.run_filter(mine="going"), ["Pottery"])
        self.assertEqual(len(svc.filter_events(self.host, svc.EventFilters(mine="hosting"))), 4)

    def test_bad_values_are_ignored_and_round_trip(self):
        f = svc.EventFilters.from_querydict({"when": "someday", "price": "cheap", "interest": ["Nope"], "from": "x"})
        self.assertFalse(f.active)
        f = svc.EventFilters.from_querydict({"when": "today", "interest": ["Music"], "from": "2025-10-17"})
        self.assertEqual(svc.EventFilters.from_querydict(f.as_dict()), f)


class ProfileTests(EventTestBase):
    def test_profile_contexts_include_upcoming_rsvps(self):
        public = make(self.host, title="Public one")
        private = make(self.host, title="Connections only", visibility="connections", start=later(2))
        past = make(self.host, title="Already over", start=later(0, 0) - timedelta(days=2))
        RSVP.objects.create(event=past, user=self.friend)
        svc.rsvp(self.friend, public)
        svc.rsvp(self.friend, private)
        self.client.force_login(self.friend)
        r = self.client.get("/profile")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(list(r.context["upcoming_events"]), [public, private])
        self.client.force_login(self.me)  # not connected to the host: can't see the private event
        r = self.client.get(f"/u/{self.friend.pk}")
        self.assertEqual(list(r.context["upcoming_events"]), [public])


def ago(days, hour=19):
    """`days` before now at `hour`:00 Boston time (the event then lasts 2 hours via make())."""
    base = clock.now().astimezone(ET) - timedelta(days=days)
    return base.replace(hour=hour, minute=0, second=0, microsecond=0)


class PastEventTests(EventTestBase):
    """The 30-day "Past" window, and the cleanup that keeps older events but strips their flyers."""

    def setUp(self):
        super().setUp()
        svc.reset_strip_timer()
        self.recent = make(self.host, title="Recent", start=ago(2))
        self.older = make(self.host, title="Older", start=ago(20))
        self.expired = make(self.host, title="Expired", start=ago(40))
        self.upcoming = make(self.host, title="Upcoming")

    def test_window_is_the_last_30_days_newest_first(self):
        self.assertEqual(list(svc.past_events(self.me)), [self.recent, self.older])
        edge = make(self.host, title="Edge", start=clock.now() - svc.PAST_WINDOW - timedelta(hours=1),
                    end=clock.now() - svc.PAST_WINDOW)  # ended exactly 30 days ago: out
        self.assertNotIn(edge, svc.past_events(self.me))
        clock.advance(timedelta(days=11))  # "Older" is now 31 days past
        self.assertEqual([e.title for e in svc.past_events(self.me)], ["Upcoming", "Recent"])

    def test_event_in_progress_is_not_past(self):
        live = make(self.host, title="Live", start=clock.now() - timedelta(hours=1))
        self.assertNotIn(live, svc.past_events(self.me))
        self.assertIn(live, svc.visible_events(self.me))

    def test_visibility_and_blocks_still_apply(self):
        private = make(self.host, title="Private", visibility="connections", start=ago(3))
        self.assertIn(private, svc.past_events(self.friend))
        self.assertNotIn(private, svc.past_events(self.me))
        accounts.block(self.me, self.host)
        self.assertEqual(list(svc.past_events(self.me)), [])

    def test_past_filter_and_mine_past(self):
        def titles(me, **params):
            return [e.title for e in svc.filter_events(me, svc.EventFilters.from_querydict(params))]

        self.assertEqual(titles(self.me, past="1"), ["Recent", "Older"])
        self.assertEqual(titles(self.me, past="1", q="old"), ["Older"])
        self.assertNotIn("Recent", titles(self.me))  # the default list stays upcoming-only
        f = svc.EventFilters.from_querydict({"past": "1"})
        self.assertFalse(f.active)
        self.assertEqual(svc.EventFilters.from_querydict(f.as_dict()), f)
        RSVP.objects.create(event=self.older, user=self.me)
        self.assertEqual(titles(self.me, mine="past"), ["Older"])  # went to it
        self.assertEqual(titles(self.host, mine="past"), ["Recent", "Older"])  # hosted them

    def test_past_for_user_lists_rsvps_and_hosted_events_the_viewer_can_see(self):
        private = make(self.host, title="Private", visibility="connections", start=ago(3))
        for ev in (self.recent, private, self.expired, self.upcoming):
            RSVP.objects.create(event=ev, user=self.friend)
        self.assertEqual(svc.past_for_user(self.friend, self.friend), [self.recent, private])
        self.assertEqual(svc.past_for_user(self.me, self.friend), [self.recent])
        # Hosts get what they posted, newest first; other viewers only what they're allowed to see.
        self.assertEqual(svc.past_for_user(self.host, self.host), [self.recent, private, self.older])
        self.assertEqual(svc.past_for_user(self.me, self.host), [self.recent, self.older])

    def with_flyer(self, ev):
        ev.flyer = SimpleUploadedFile("f.png", b"png", content_type="image/png")
        ev.save()
        return ev.flyer

    @override_settings(MEDIA_ROOT=__import__("tempfile").mkdtemp())
    def test_old_events_are_kept_with_rsvps_and_waitlist_but_lose_their_flyer(self):
        flyer = self.with_flyer(self.expired)
        recent_flyer = self.with_flyer(self.recent)
        updated = Event.objects.get(pk=self.expired.pk).updated_at
        RSVP.objects.create(event=self.expired, user=self.me)
        WaitlistEntry.objects.create(event=self.expired, user=self.friend)
        self.assertTrue(flyer.storage.exists(flyer.name))
        self.assertEqual(svc.strip_expired_flyers(), 1)
        kept = Event.objects.get(pk=self.expired.pk)
        self.assertEqual(kept.flyer.name, "")
        self.assertEqual(kept.flyer_url, "")
        self.assertEqual(kept.updated_at, updated)  # not an edit
        self.assertFalse(flyer.storage.exists(flyer.name))
        self.assertTrue(RSVP.objects.filter(event=kept, user=self.me).exists())
        self.assertTrue(WaitlistEntry.objects.filter(event=kept, user=self.friend).exists())
        self.assertTrue(recent_flyer.storage.exists(recent_flyer.name))  # still in the Past window
        self.assertEqual(set(Event.objects.all()), {self.recent, self.older, self.expired, self.upcoming})
        self.assertEqual(svc.strip_expired_flyers(), 0)  # nothing left to strip

    def test_old_events_stay_out_of_past_lists_and_calendar(self):
        RSVP.objects.create(event=self.expired, user=self.me)
        svc.strip_expired_flyers()
        self.assertNotIn(self.expired, svc.past_events(self.me))
        self.assertNotIn(self.expired, svc.past_for_user(self.me, self.me))
        self.assertNotIn(self.expired, svc.past_for_user(self.host, self.host))
        self.client.force_login(self.me)
        self.assertNotContains(self.client.get("/calendar?date=" + self.expired.start.astimezone(ET).date().isoformat()), "Expired")

    @override_settings(MEDIA_ROOT=__import__("tempfile").mkdtemp())
    def test_strip_runs_at_most_hourly_and_from_requests(self):
        self.with_flyer(self.expired)
        self.assertEqual(svc.strip_flyers_if_due(), 1)
        also = make(self.host, title="Also expired", start=ago(45))
        self.with_flyer(also)
        self.assertEqual(svc.strip_flyers_if_due(), 0)  # not due yet
        clock.advance(svc.STRIP_EVERY)
        self.client.force_login(self.me)
        self.client.get("/events")  # the middleware strips on the next due request
        also.refresh_from_db()
        self.assertEqual(also.flyer.name, "")

    @override_settings(MEDIA_ROOT=__import__("tempfile").mkdtemp())
    def test_management_command(self):
        from io import StringIO

        from django.core.management import call_command

        self.with_flyer(self.expired)
        out = StringIO()
        call_command("strip_old_flyers", stdout=out)
        self.assertIn("Removed 1 old flyer.", out.getvalue())
        self.assertTrue(Event.objects.filter(pk=self.expired.pk).exists())


class ActionTests(EventTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.host)

    def test_create_edit_delete(self):
        r = self.client.post("/events/create", form(capacity="10"), **FETCH)
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["ok"])
        ev = Event.objects.get(pk=body["event_id"])
        self.assertEqual((ev.title, ev.capacity, ev.interest_tags), ("Pickup soccer", 10, ["Sports", "Fitness"]))
        self.assertEqual(ev.start.astimezone(ET).hour, later(2).hour)

        r = self.client.post(f"/events/{ev.pk}/edit", {"title": "Pickup soccer (moved)", "capacity": ""}, **FETCH)
        self.assertTrue(r.json()["ok"])
        ev.refresh_from_db()
        self.assertEqual((ev.title, ev.capacity, ev.location), ("Pickup soccer (moved)", None, "Shea Field"))

        self.client.force_login(self.me)
        self.assertEqual(self.client.post(f"/events/{ev.pk}/delete", **FETCH).status_code, 403)
        self.client.force_login(self.host)
        r = self.client.post(f"/events/{ev.pk}/delete", **FETCH)
        self.assertEqual(r.json()["deleted"], ev.pk)
        self.assertFalse(Event.objects.filter(pk=ev.pk).exists())

    def test_create_errors_and_flyer(self):
        r = self.client.post("/events/create", form(title="", start="not a date", tags=[]), **FETCH)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.json()["errors"]), {"start"})  # unparseable input is reported before validation
        r = self.client.post("/events/create", form(title="", tags=[]), **FETCH)
        self.assertEqual(set(r.json()["errors"]), {"title", "interest_tags"})
        doc = SimpleUploadedFile("flyer.txt", b"hello", content_type="text/plain")
        r = self.client.post("/events/create", form(flyer=doc), **FETCH)
        self.assertIn("flyer", r.json()["errors"])

    def test_rsvp_actions(self):
        ev = make(self.host, capacity=1)
        self.client.force_login(self.me)
        r = self.client.post(f"/events/{ev.pk}/rsvp", **FETCH).json()
        self.assertEqual((r["state"], r["going"], r["spots_left"]), ("going", 1, 0))
        self.client.force_login(self.friend)
        r = self.client.post(f"/events/{ev.pk}/rsvp", **FETCH).json()
        self.assertEqual(r["state"], "waitlist")
        self.client.force_login(self.me)
        r = self.client.post(f"/events/{ev.pk}/rsvp/cancel", **FETCH).json()
        self.assertEqual((r["state"], r["going"]), ("full", 1))  # friend took the freed seat
        self.assertTrue(svc.is_going(self.friend, ev))

    def test_hidden_events_404_and_get_not_allowed(self):
        private = make(self.host, visibility="connections")
        self.client.force_login(self.me)
        self.assertEqual(self.client.post(f"/events/{private.pk}/rsvp", **FETCH).status_code, 404)
        self.assertEqual(self.client.get("/events/create").status_code, 405)

    def test_plain_form_post_redirects(self):
        r = self.client.post("/events/create", form(next="/profile"))
        self.assertRedirects(r, "/profile", fetch_redirect_response=False)


class CalendarTests(EventTestBase):
    """events.calendar on the demo clock: Friday Oct 17, 2025, 5:30pm ET."""

    def at(self, month, day, hour):
        return datetime(2025, month, day, hour, tzinfo=ET)

    def test_grid_is_whole_sunday_weeks(self):
        from datetime import date

        from events.calendar import month_grid

        oct_ = month_grid(self.me, date(2025, 10, 9), selected=date(2025, 10, 20))
        self.assertEqual(oct_.title, "October 2025")
        self.assertEqual(len(oct_.weeks), 5)
        self.assertTrue(all(len(w) == 7 for w in oct_.weeks))
        self.assertEqual(oct_.weeks[0][0].date, date(2025, 9, 28))  # a Sunday
        self.assertEqual(oct_.weeks[-1][-1].date, date(2025, 11, 1))  # a Saturday
        self.assertFalse(oct_.weeks[0][0].in_month)
        days = [d for w in oct_.weeks for d in w]
        self.assertEqual([d.date.day for d in days if d.is_today], [17])
        self.assertEqual([d.date.day for d in days if d.is_selected], [20])
        self.assertEqual((oct_.prev_first, oct_.next_first), (date(2025, 9, 1), date(2025, 11, 1)))
        self.assertEqual(len(month_grid(self.me, date(2026, 2, 1)).weeks), 4)  # Feb 2026 starts on a Sunday
        self.assertEqual(len(month_grid(self.me, date(2026, 8, 1)).weeks), 6)  # Aug 2026 starts on a Saturday
        self.assertEqual(month_grid(self.me, date(2025, 12, 1)).next_first, date(2026, 1, 1))

    @override_settings(EVENTS_CLUB_DIRECTORY=FAKE_DIRECTORY)
    def test_counts_split_mine_and_others_with_visibility(self):
        from datetime import date

        from events.calendar import month_grid

        officer = student("officer")
        make(self.me, title="Mine", start=self.at(10, 20, 18))
        going = make(self.host, title="Going", start=self.at(10, 20, 12))
        RSVP.objects.create(event=going, user=self.me)
        full = make(self.host, title="Waiting", start=self.at(10, 21, 18), capacity=1)
        RSVP.objects.create(event=full, user=self.friend)
        WaitlistEntry.objects.create(event=full, user=self.me)
        make(self.host, title="Open", start=self.at(10, 20, 9))
        make(self.stranger, title="Hidden", start=self.at(10, 20, 10), visibility="connections")
        make(self.host, title="Recent", start=self.at(10, 10, 19))  # in the past, within 30 days
        make(self.host, title="Too old", start=self.at(9, 15, 19))  # past the 30-day window
        make(self.host, title="Club run", start=self.at(10, 22, 7), host_club_id="c_run")
        grid = {d.date: d for w in month_grid(self.me, date(2025, 10, 1)).weeks for d in w}
        self.assertEqual((grid[date(2025, 10, 20)].mine_count, grid[date(2025, 10, 20)].other_count), (2, 1))
        self.assertEqual(grid[date(2025, 10, 21)].mine_count, 1)  # waitlisted counts as yours
        self.assertEqual(grid[date(2025, 10, 10)].other_count, 1)
        self.assertEqual(grid[date(2025, 10, 22)].other_count, 1)
        sept = {d.date: d for w in month_grid(self.me, date(2025, 9, 1)).weeks for d in w}
        self.assertEqual(sept[date(2025, 9, 15)].other_count, 0)
        officer_grid = {d.date: d for w in month_grid(officer, date(2025, 10, 1)).weeks for d in w}
        self.assertEqual(officer_grid[date(2025, 10, 22)].mine_count, 1)  # managed through the club
        accounts.block(self.me, self.host)
        grid = {d.date: d for w in month_grid(self.me, date(2025, 10, 1)).weeks for d in w}
        self.assertEqual((grid[date(2025, 10, 20)].mine_count, grid[date(2025, 10, 20)].other_count), (1, 0))

    def test_day_agenda_lists_mine_first_then_also_happening(self):
        from datetime import date

        from events.calendar import day_agenda

        late = make(self.host, title="Late show", start=self.at(10, 20, 21))
        early = make(self.host, title="Breakfast", start=self.at(10, 20, 8))
        mine = make(self.me, title="My talk", start=self.at(10, 20, 15))
        going = make(self.host, title="Lunch", start=self.at(10, 20, 12))
        RSVP.objects.create(event=going, user=self.me)
        make(self.host, title="Next day", start=self.at(10, 21, 9))
        make(self.stranger, title="Hidden", start=self.at(10, 20, 10), visibility="connections")
        yours, others = day_agenda(self.me, date(2025, 10, 20))
        self.assertEqual(yours, [going, mine])
        self.assertEqual(others, [early, late])
        self.assertEqual(day_agenda(self.me, date(2025, 10, 19)), ([], []))

    def test_today_includes_events_already_over(self):
        from events.calendar import day_agenda

        earlier = make(self.host, title="This morning", start=self.at(10, 17, 9))  # ended at 11am
        self.assertEqual(day_agenda(self.me, clock.now().astimezone(ET).date()), ([], [earlier]))

    def test_parse_day(self):
        from datetime import date

        from events.calendar import parse_day

        self.assertEqual(parse_day("2025-12-25"), date(2025, 12, 25))
        for bad in (None, "", "2025-13-01", "tomorrow", "9999-01-01"):
            self.assertEqual(parse_day(bad), date(2025, 10, 17), bad)


class CalendarLookbackTests(EventTestBase):
    """The calendar only reaches back the 30 days events are kept (today is Oct 17, 2025)."""

    def test_earliest_day_and_clamping(self):
        from datetime import date

        from events.calendar import earliest_day, parse_day

        self.assertEqual(earliest_day(), date(2025, 9, 17))
        self.assertEqual(parse_day("2025-09-01"), date(2025, 9, 17))
        self.assertEqual(parse_day("2025-09-17"), date(2025, 9, 17))
        self.assertEqual(parse_day("2024-01-01"), date(2025, 9, 17))

    def test_grid_marks_days_out_of_range_and_stops_going_back(self):
        from datetime import date

        from events.calendar import month_grid

        sept = month_grid(self.me, date(2025, 9, 17))
        days = {d.date: d for w in sept.weeks for d in w}
        self.assertTrue(days[date(2025, 9, 16)].out_of_range)
        self.assertFalse(days[date(2025, 9, 17)].out_of_range)
        self.assertFalse(sept.has_prev)  # all of August is past the window
        oct_ = month_grid(self.me, date(2025, 10, 1))
        self.assertTrue(oct_.has_prev)
        self.assertEqual(oct_.prev_day, date(2025, 9, 17))  # not Sept 1, which can't be shown

    def test_agenda_before_the_window_is_empty_though_old_events_are_kept(self):
        from datetime import date

        from events.calendar import day_agenda, month_grid

        old = make(self.host, title="Too old", start=datetime(2025, 9, 10, 19, tzinfo=ET))
        self.assertEqual(day_agenda(self.me, date(2025, 9, 10)), ([], []))
        days = {d.date: d for w in month_grid(self.me, date(2025, 9, 1)).weeks for d in w}
        self.assertEqual(days[date(2025, 9, 10)].other_count, 0)
        self.assertTrue(Event.objects.filter(pk=old.pk).exists())  # not deleted, just never shown
