"""Unit tests for the business rules and formatters (spec §16.2).

Run: .venv/bin/python manage.py test turma
"""

from datetime import datetime, timedelta

from django.core.management import call_command
from django.test import TestCase

from accounts import services as acc
from accounts.models import Connection, Notification, User
from core import clock, fmt
from core.clock import ET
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
        self.assertEqual(acc.reason_line(self.jordan, self.u("u_kai")), "Running")


class PrivacyTests(SeededTestCase):
    def test_bio_visibility(self) -> None:
        dana = self.u("u_dana")  # bio/interests: connections only
        self.assertFalse(acc.can_see_bio(self.jordan, dana))
        self.assertTrue(acc.can_see_major(self.jordan, dana))
        acc.accept_connection(self.jordan, Connection.objects.get(from_user=dana, to_user=self.jordan))
        self.assertTrue(acc.can_see_bio(self.jordan, dana))


    def test_notification_prefs(self) -> None:
        kai = self.u("u_kai")
        kai.notify_connection_requests = "email"
        kai.save()
        acc.request_connection(self.jordan, kai)
        self.assertFalse(Notification.objects.filter(user=kai).exists())  # email only: no bell row


class MessagingTests(SeededTestCase):
    def test_unread_and_filters(self) -> None:
        self.assertEqual(msg.unread_thread_count(self.jordan), 1)
        kinds = {r.thread.pk: r.filter_kind for r in msg.rows_for(self.jordan)}
        self.assertEqual(kinds["t_mateo"], "dm")
        self.assertNotIn("t_mateo", {r.thread.pk for r in msg.rows_for(self.jordan, "group")})
        msg.mark_read(self.jordan, Thread.objects.get(pk="t_mateo"))
        self.assertEqual(msg.unread_thread_count(self.jordan), 0)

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
