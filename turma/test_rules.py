"""Unit tests for the business rules and formatters (spec §16.2).

Run: .venv/bin/python manage.py test turma
"""

from datetime import datetime, timedelta

from django.core.management import call_command
from django.test import TestCase

from accounts import services as acc
from accounts.models import Connection, Notification, User
from clubs import services as clubs
from clubs.models import Club
from core import clock, fmt
from core.clock import ET
from events import services as ev
from events.models import Event
from market import services as mk
from market.models import Listing
from messaging import services as msg
from messaging.models import Thread


def at(*a: int) -> datetime:
    return datetime(*a, tzinfo=ET)


class FormatterTests(TestCase):
    def tearDown(self) -> None:
        clock.reset()

    def test_times_and_ranges(self) -> None:
        self.assertEqual(fmt.time_text(at(2025, 10, 17, 19)), "7pm")
        self.assertEqual(fmt.time_text(at(2025, 10, 17, 19, 30)), "7:30pm")
        self.assertEqual(fmt.range_text(at(2025, 10, 17, 19), at(2025, 10, 17, 22)), "7–10pm")
        self.assertEqual(fmt.range_text(at(2025, 10, 18, 11), at(2025, 10, 18, 14)), "11am–2pm")
        self.assertEqual(fmt.range_text(at(2025, 10, 18, 9), at(2025, 10, 18, 10, 30)), "9–10:30am")
        self.assertEqual(fmt.eyebrow(at(2025, 10, 18, 20)), "SAT · 8PM")
        self.assertEqual(fmt.long_date(at(2025, 10, 17, 19), at(2025, 10, 17, 22)), "Fri Oct 17 · 7–10pm")

    def test_tonight_and_date_tiles(self) -> None:
        self.assertEqual(fmt.flyer_date(at(2025, 10, 17, 19)), {"small": "TONIGHT", "big": "7PM"})
        self.assertEqual(fmt.flyer_date(at(2025, 10, 22, 18)), {"small": "OCT", "big": "22"})
        self.assertEqual(fmt.date_tile(at(2025, 10, 18, 9)), {"eyebrow": "SAT", "day": "18"})
        self.assertEqual(fmt.date_tile(at(2026, 4, 20, 9)), {"eyebrow": "APR", "day": "20"})

    def test_relative_times(self) -> None:
        n = clock.now()
        self.assertEqual(fmt.rel_short(n - timedelta(minutes=20)), "20m")
        self.assertEqual(fmt.rel_ago(n - timedelta(minutes=2, seconds=5)), "2m ago")
        self.assertEqual(fmt.rel_notif(n - timedelta(hours=26)), "Yesterday")
        self.assertEqual(fmt.rel_notif(at(2025, 10, 3, 10)), "Oct 3")
        self.assertEqual(fmt.greeting(), "Good evening")

    def test_text(self) -> None:
        self.assertEqual(fmt.name_with_year("Amara K.", "2029"), "Amara K. ’29")
        self.assertEqual(fmt.compact_count(1200), "1.2k")
        self.assertEqual(fmt.compact_count(640), "640")
        self.assertEqual(fmt.and_list(["Running", "Live music", "CS"]), "Running, Live music and CS")
        self.assertEqual(fmt.price_text(0), "Free")
        self.assertEqual(fmt.area_campus("Off-campus"), "off campus")


class SeededTestCase(TestCase):
    def setUp(self) -> None:
        call_command("seed", stdout=open("/dev/null", "w"))
        self.jordan = User.objects.get(pk="u_jordan")

    def tearDown(self) -> None:
        clock.reset()

    def u(self, pk: str) -> User:
        return User.objects.get(pk=pk)


class ConnectionTests(SeededTestCase):
    def test_states_from_seed(self) -> None:
        self.assertEqual(acc.relation(self.jordan, self.u("u_mateo")), "connected")
        self.assertEqual(acc.relation(self.jordan, self.u("u_dana")), "received")
        self.assertEqual(acc.relation(self.jordan, self.u("u_nora")), "sent")
        self.assertEqual(acc.relation(self.jordan, self.u("u_kai")), "none")

    def test_request_accept_notifies_both(self) -> None:
        kai = self.u("u_kai")
        acc.request_connection(self.jordan, kai, "hi")
        self.assertTrue(Notification.objects.filter(user=kai, kind="connection_request").exists())
        c = Connection.objects.get(from_user=self.jordan, to_user=kai)
        acc.accept_connection(kai, c)
        self.assertEqual(acc.relation(self.jordan, kai), "connected")
        self.assertTrue(Notification.objects.filter(user=self.jordan, kind="connection_accepted").exists())

    def test_decline_is_silent_and_removes_from_sent(self) -> None:
        dana = self.u("u_dana")
        c = Connection.objects.get(from_user=dana, to_user=self.jordan)
        before = Notification.objects.filter(user=dana).count()
        acc.decline_connection(self.jordan, c)
        self.assertEqual(acc.relation(dana, self.jordan), "none")
        self.assertEqual(Notification.objects.filter(user=dana).count(), before)
        self.assertFalse(acc.sent_requests(dana).exists())

    def test_requesting_someone_who_asked_you_accepts(self) -> None:
        acc.request_connection(self.jordan, self.u("u_theo"))
        self.assertEqual(acc.relation(self.jordan, self.u("u_theo")), "connected")

    def test_block_removes_connection_and_hides(self) -> None:
        mateo = self.u("u_mateo")
        acc.block(self.jordan, mateo)
        self.assertEqual(acc.relation(self.jordan, mateo), "blocked")
        self.assertNotIn(mateo, acc.visible_users(self.jordan))
        self.assertFalse(Connection.objects.filter(from_user=self.jordan, to_user=mateo).exists())

    def test_daily_limit(self) -> None:
        others = list(User.objects.exclude(pk="u_jordan"))
        from accounts.models import ConnectionRequestLog

        for _ in range(acc.DAILY_REQUEST_LIMIT):
            ConnectionRequestLog.objects.create(user=self.jordan)
        with self.assertRaisesMessage(acc.ServiceError, "You’ve sent a lot of requests today"):
            acc.request_connection(self.jordan, next(u for u in others if acc.relation(self.jordan, u) == "none"))

    def test_banner_and_reasons(self) -> None:
        self.assertEqual(acc.requests_banner_text(self.jordan), "Dana L. and Theo B. want to connect")
        self.assertEqual(acc.reason_line(self.jordan, self.u("u_dana")), "Economics · 2 mutual friends")
        self.assertEqual(acc.reason_line(self.jordan, self.u("u_kai")), "3 mutual clubs")


class PrivacyTests(SeededTestCase):
    def test_bio_visibility(self) -> None:
        dana = self.u("u_dana")  # bio/interests: connections only
        self.assertFalse(acc.can_see_bio(self.jordan, dana))
        self.assertTrue(acc.can_see_major(self.jordan, dana))
        acc.accept_connection(self.jordan, Connection.objects.get(from_user=dana, to_user=self.jordan))
        self.assertTrue(acc.can_see_bio(self.jordan, dana))

    def test_clubs_and_rsvps_connections_only(self) -> None:
        self.assertTrue(acc.can_see_connection_details(self.jordan, self.u("u_sarah")))
        self.assertFalse(acc.can_see_connection_details(self.jordan, self.u("u_kai")))

    def test_notification_prefs(self) -> None:
        kai = self.u("u_kai")
        kai.pref_connection_requests = False
        kai.save()
        acc.request_connection(self.jordan, kai)
        self.assertFalse(Notification.objects.filter(user=kai).exists())


class MessagingTests(SeededTestCase):
    def test_unread_and_filters(self) -> None:
        self.assertEqual(msg.unread_thread_count(self.jordan), 3)
        kinds = {r.thread.pk: r.filter_kind for r in msg.rows_for(self.jordan)}
        self.assertEqual(kinds["t_mateo"], "dm")
        self.assertNotIn("t_mateo", {r.thread.pk for r in msg.rows_for(self.jordan, "market")})
        msg.mark_read(self.jordan, Thread.objects.get(pk="t_run"))
        self.assertEqual(msg.unread_thread_count(self.jordan), 2)

    def test_connections_only(self) -> None:
        with self.assertRaises(acc.ServiceError):
            msg.dm_with(self.jordan, self.u("u_kai"))
        with self.assertRaises(acc.ServiceError):
            msg.start_chat(self.jordan, "dm", ["u_kai"])
        with self.assertRaises(acc.ServiceError):
            msg.start_chat(self.jordan, "group", ["u_mateo", "u_amara"], name="")
        t = msg.start_chat(self.jordan, "group", ["u_mateo", "u_amara"], name="Reservoir crew")
        self.assertEqual(t.participants.count(), 3)
        self.assertEqual(msg.start_chat(self.jordan, "dm", ["u_mateo"]).pk, "t_mateo")

    def test_removed_connection_makes_dm_read_only(self) -> None:
        t = Thread.objects.get(pk="t_mateo")
        self.assertTrue(msg.can_send(self.jordan, t)[0])
        acc.remove_connection(self.jordan, self.u("u_mateo"))
        ok, reason = msg.can_send(self.jordan, t)
        self.assertFalse(ok)
        self.assertEqual(reason, "You’re no longer connected. Connect again to message.")

    def test_message_notifications_throttled(self) -> None:
        mateo = self.u("u_mateo")
        t = Thread.objects.get(pk="t_mateo")
        for text in ["one", "two", "three"]:
            msg.send(self.jordan, t, text)
        self.assertEqual(Notification.objects.filter(user=mateo, kind="message").count(), 1)
        clock.advance(timedelta(minutes=11))
        msg.send(self.jordan, t, "four")
        self.assertEqual(Notification.objects.filter(user=mateo, kind="message").count(), 2)

    def test_club_inquiry_open_to_anyone(self) -> None:
        t = msg.club_inquiry(self.jordan, Club.objects.get(pk="c_music"))
        self.assertTrue(msg.can_send(self.jordan, t)[0])


class EventTests(SeededTestCase):
    def test_counts(self) -> None:
        self.assertEqual(Event.objects.get(pk="e_acoustic").going_count, 42)
        self.assertEqual(Event.objects.get(pk="e_modsocial").going_count, 60)
        self.assertEqual(Event.objects.get(pk="e_pancakes").going_count, 77)

    def test_rsvp_notifies_host_and_adds_to_calendar(self) -> None:
        e = Event.objects.get(pk="e_pandas")
        ev.rsvp(self.jordan, e)
        self.assertEqual(ev.rsvp_state(self.jordan, e), "going")
        badge = {i.event.pk: i.badge for i in ev.agenda(self.jordan)}["e_pandas"]
        self.assertEqual(badge, "Going")
        self.assertTrue(Notification.objects.filter(user=self.u("u_priya_n"), kind="rsvp_to_your_event").exists())
        ev.cancel_rsvp(self.jordan, e)
        self.assertEqual({i.event.pk: i.badge for i in ev.agenda(self.jordan)}["e_pandas"], "Club")

    def test_capacity_waitlist_and_promotion(self) -> None:
        e = Event.objects.get(pk="e_photo")
        e.capacity = 13
        e.save()
        ev.rsvp(self.u("u_kai"), e)  # 12 base + 1 = full
        self.assertEqual(ev.rsvp_state(self.jordan, e), "full")
        with self.assertRaises(acc.ServiceError):
            ev.rsvp(self.jordan, e)
        ev.join_waitlist(self.jordan, e)
        self.assertEqual(ev.rsvp_state(self.jordan, e), "waitlist")
        ev.cancel_rsvp(self.u("u_kai"), e)
        self.assertEqual(ev.rsvp_state(self.jordan, e), "going")
        self.assertTrue(Notification.objects.filter(user=self.jordan, text__startswith="A spot opened up").exists())

    def test_calendar_precedence_and_groups(self) -> None:
        got = [(i.group, i.event.pk, i.badge) for i in ev.agenda(self.jordan)]
        self.assertEqual(got[0], ("This week", "e_acoustic", "Going"))
        self.assertIn(("Next week", "e_pancakes", "Going"), got)  # hosting counts as Going
        self.assertIn(("Later", "e_marathon", "Club"), got)
        ev.toggle_interested(self.jordan, Event.objects.get(pk="e_watch"))
        self.assertIn(("This week", "e_watch", "Interested"), [(i.group, i.event.pk, i.badge) for i in ev.agenda(self.jordan)])

    def test_filters(self) -> None:
        tonight = [e.pk for e in ev.filter_events(self.jordan, ev.EventFilters(when="tonight"))]
        self.assertEqual(tonight, ["e_acoustic", "e_modsocial"])
        paid = [e.pk for e in ev.filter_events(self.jordan, ev.EventFilters(paid=True))]
        self.assertEqual(paid, ["e_watch"])
        academic = {e.pk for e in ev.filter_events(self.jordan, ev.EventFilters(types=("Academic",)))}
        self.assertIn("e_pancakes", academic)  # Study counts as Academic
        mods = {e.pk for e in ev.filter_events(self.jordan, ev.EventFilters(areas=("Mods",)))}
        self.assertEqual(mods, {"e_modsocial", "e_watch", "e_tailgate"})

    def test_invite_only_visibility(self) -> None:
        e = Event.objects.create(
            title="Secret", host_user=self.u("u_kai"), start=at(2025, 10, 20, 19), end=at(2025, 10, 20, 21),
            place="Quad", description="x", visibility="invite",
        )
        self.assertFalse(ev.can_see(self.jordan, e))
        e.invited_users.add(self.jordan)
        self.assertTrue(ev.can_see(self.jordan, e))

    def test_reminder_two_hours_before(self) -> None:
        e = Event.objects.get(pk="e_run_weekly")  # Sat 9am, Jordan going
        clock.advance(at(2025, 10, 18, 7, 30) - clock.now())
        ev.run_reminders(self.jordan)
        ev.run_reminders(self.jordan)
        self.assertEqual(Notification.objects.filter(user=self.jordan, href=f"/events/{e.pk}", kind="event_reminder").count(), 1)

    def test_ics(self) -> None:
        text = ev.ics_for([Event.objects.get(pk="e_acoustic")])
        self.assertIn("DTSTART:20251017T230000Z", text)
        self.assertIn("SUMMARY:Acoustic Night at The Rat", text)


class ClubTests(SeededTestCase):
    def test_follow_counts_and_leave(self) -> None:
        music = Club.objects.get(pk="c_music")
        self.assertEqual(music.member_count, 156)
        self.assertEqual(clubs.follow(self.jordan, music), "joined")
        self.assertEqual(music.member_count, 157)
        clubs.leave(self.jordan, music)
        self.assertEqual(music.member_count, 156)
        self.assertEqual(Club.objects.get(pk="c_run").member_count, 214)

    def test_private_club_requests(self) -> None:
        music = Club.objects.get(pk="c_music")
        music.privacy = "private"
        music.save()
        self.assertEqual(clubs.follow(self.jordan, music), "requested")
        self.assertFalse(clubs.is_member(self.jordan, music))

    def test_create_is_pending_and_creator_only(self) -> None:
        c = clubs.create_club(self.jordan, name="BC Climbing Club", type="club", category="Sports",
                              bio="Bouldering every week at the rec center.", privacy="public", group_chat=True)
        self.assertEqual(c.status, "pending")
        self.assertTrue(clubs.can_view(self.jordan, c))
        self.assertFalse(clubs.can_view(self.u("u_kai"), c))
        self.assertTrue(clubs.is_officer(self.jordan, c))
        with self.assertRaises(acc.ServiceError):
            clubs.create_club(self.jordan, name="bc climbing club", type="club", category="Sports",
                              bio="Duplicate name should fail here.", privacy="public", group_chat=False)

    def test_announcement_once_per_week(self) -> None:
        run = Club.objects.get(pk="c_run")
        n = clubs.announce(self.jordan, run, "Long run moved to 8am")
        self.assertEqual(n, 214)
        self.assertTrue(Notification.objects.filter(user=self.u("u_mateo"), kind="club_update").exists())
        with self.assertRaises(acc.ServiceError):
            clubs.announce(self.jordan, run, "Another one")
        clock.advance(timedelta(days=3))  # Fri → Mon
        clubs.announce(self.jordan, run, "New week")
        with self.assertRaises(acc.ServiceError):
            clubs.announce(self.jordan, Club.objects.get(pk="c_dss"), "Not an officer")


class MarketTests(SeededTestCase):
    def test_browse_excludes_mine_and_sold(self) -> None:
        titles = [x.pk for x in mk.browse(self.jordan, mk.MarketFilters())]
        self.assertNotIn("l_textbook", titles)
        self.assertNotIn("l_lamp_sold", titles)
        self.assertEqual(titles[0], "l_fridge")
        free = [x.pk for x in mk.browse(self.jordan, mk.MarketFilters(free=True))]
        self.assertEqual(free, ["l_boxes"])
        moveout = [x.pk for x in mk.browse(self.jordan, mk.MarketFilters(move_out=True))]
        self.assertEqual(moveout[:2], ["l_boxes", "l_fridge"])

    def test_cta_states(self) -> None:
        self.assertEqual(mk.cta_state(self.jordan, Listing.objects.get(pk="l_fridge")), "connected")
        self.assertEqual(mk.cta_state(self.jordan, Listing.objects.get(pk="l_boxes")), "pending")  # Theo asked Jordan
        self.assertEqual(mk.cta_state(self.jordan, Listing.objects.get(pk="l_textbook")), "own")
        self.assertEqual(mk.cta_state(self.jordan, Listing.objects.get(pk="l_lamp_sold")), "sold")

    def test_connect_to_message_note(self) -> None:
        kai = self.u("u_kai")
        item = Listing.objects.create(seller=kai, title="Skis", price=50, category="Other", description="x",
                                      spot="Walsh", area="Lower", meetup_spot="Walsh lobby")
        self.assertEqual(mk.cta_state(self.jordan, item), "none")
        mk.connect_to_message(self.jordan, item)
        c = Connection.objects.get(from_user=self.jordan, to_user=kai)
        self.assertEqual(c.note, "About your listing: Skis. Is it still available?")

    def test_mark_sold_and_rating(self) -> None:
        item = Listing.objects.get(pk="l_textbook")
        mike = self.u("u_mike")
        self.assertEqual(mk.interested_buyers(item), [mike])
        mk.mark_sold(self.jordan, item, mike)
        self.assertTrue(item.is_sold)
        self.assertNotIn(item, mk.browse(mike, mk.MarketFilters()))
        t = Thread.objects.get(pk="t_mike")
        self.assertTrue(t.messages.filter(system="rating-request", rating_for=mike).exists())
        mk.rate(mike, item, self.jordan, 5)
        self.assertEqual(self.u("u_jordan").rating, 5.0)
        with self.assertRaises(acc.ServiceError):
            mk.rate(self.u("u_kai"), item, self.jordan, 4)

    def test_listing_validation(self) -> None:
        errors = mk.validate_listing(mk.ListingInput("", "", "Nope", "", "Somewhere"), 0)
        self.assertEqual(set(errors), {"photos", "title", "price", "category", "description", "meetup_spot"})


class SignInTests(TestCase):
    def test_only_verified_bc_accounts(self) -> None:
        r = acc.sign_in_with_google_profile("alex.m@gmail.com", True, "gmail.com", "Alex M")
        self.assertEqual(r.blocked_email, "alex.m@gmail.com")
        self.assertFalse(User.objects.exists())
        r = acc.sign_in_with_google_profile("x@bc.edu", False, "bc.edu", "X Y")
        self.assertIsNone(r.user)
        r = acc.sign_in_with_google_profile("riley.n@bc.edu", True, "bc.edu", "Riley Nguyen")
        self.assertTrue(r.is_new)
        self.assertEqual(r.user.name, "Riley N.")
        self.assertTrue(r.user.needs_onboarding)
