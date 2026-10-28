"""Notifications (spec §8): per-type In-app / Email / Both delivery, immediate connection-request
emails, throttled message emails, the bell's unread count, privacy and per-student access."""

from io import StringIO

from django.core import mail
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from unittest import mock
import smtplib
from datetime import timedelta

from accounts import services as acc
from accounts.models import Connection, EmailLog, Notification, User
from core import clock
from messaging import services as msg
from messaging.models import Thread, ThreadState

AJAX = {"HTTP_X_REQUESTED_WITH": "fetch"}


def student(pk: str, first: str, last: str, **extra) -> User:
    return User.objects.create(
        id=pk, username=pk, email=f"{pk}@bc.edu", first_name=first, last_name=last,
        name=f"{first} {last[0]}.", initials=first[0] + last[0], class_year="2027", major="Economics",
        onboarding_complete=True, **extra,
    )


def connect(a: User, b: User) -> None:
    Connection.objects.create(from_user=a, to_user=b, status=Connection.ACCEPTED)


class NotificationTestBase(TransactionTestCase):
    """Real commits, so emails queued with transaction.on_commit() are sent as in production."""
    def setUp(self):
        clock.reset()
        self.addCleanup(clock.reset)
        self.ava = student("ava", "Ava", "Morales")
        self.dana = student(
            "dana", "Dana", "Lopez", bio="Secret bio", interests=["Running"],
            privacy_bio_interests="connections", privacy_major_minor="connections",
        )
        self.sam = student("sam", "Sam", "Kim")
        mail.outbox.clear()


# ---------------------------------------------------------------- preferences and delivery

class DeliveryTests(NotificationTestBase):
    def test_defaults(self):
        self.assertEqual(self.ava.notify_connection_requests, "both")
        self.assertEqual(self.ava.notify_messages, "in_app")

    def test_connection_request_both_creates_notification_and_emails_now(self):
        acc.request_connection(self.dana, self.ava, note="Private note about the party")
        n = Notification.objects.get(user=self.ava)
        self.assertEqual((n.kind, n.text, n.href), ("connection_request", "Dana L. sent you a connection request", "/connections"))
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, ["ava@bc.edu"])
        self.assertIn("Dana L. sent you a connection request", email.subject)
        self.assertIn("/connections", email.body)
        self.assertEqual(EmailLog.objects.filter(to="ava@bc.edu").count(), 1)

    def test_in_app_only_sends_no_email(self):
        self.ava.notify_connection_requests = "in_app"
        self.ava.save()
        acc.request_connection(self.dana, self.ava)
        self.assertTrue(Notification.objects.filter(user=self.ava).exists())
        self.assertEqual(mail.outbox, [])

    def test_email_only_creates_no_bell_row(self):
        self.ava.notify_connection_requests = "email"
        self.ava.save()
        acc.request_connection(self.dana, self.ava)
        self.assertFalse(Notification.objects.filter(user=self.ava).exists())
        self.assertEqual(len(mail.outbox), 1)

    def test_accepted_request_follows_connection_preference(self):
        c = acc.request_connection(self.ava, self.dana)
        mail.outbox.clear()
        self.ava.notify_connection_requests = "in_app"
        self.ava.save()
        acc.accept_connection(self.dana, c)
        self.assertTrue(Notification.objects.filter(user=self.ava, kind="connection_accepted").exists())
        self.assertEqual(mail.outbox, [])

    def test_change_applies_to_next_notification(self):
        self.client.force_login(self.ava)
        self.client.post("/settings", {"notify_connection_requests": "email"}, **AJAX)
        self.ava.refresh_from_db()  # each request loads the student fresh, as here
        acc.request_connection(self.dana, self.ava)
        self.assertFalse(Notification.objects.filter(user=self.ava).exists())
        self.assertEqual(len(mail.outbox), 1)

    def test_invalid_channel_is_ignored(self):
        self.client.force_login(self.ava)
        self.client.post("/settings", {"notify_messages": "off", "notify_connection_requests": "carrier-pigeon"}, **AJAX)
        self.ava.refresh_from_db()
        self.assertEqual((self.ava.notify_messages, self.ava.notify_connection_requests), ("in_app", "both"))

    def test_settings_page_shows_three_choices_per_type(self):
        self.client.force_login(self.ava)
        html = self.client.get("/settings").content.decode()
        for label in ("Connection requests", "Messages", ">In-app<", ">Email<", ">Both<", "Emails go to ava@bc.edu"):
            self.assertIn(label, html)
        self.assertIn('<input type="hidden" id="d-notify_connection_requests" name="notify_connection_requests" value="both">', html)

    def test_no_notification_for_blocked_or_self(self):
        acc.block(self.ava, self.dana)
        acc.notify(self.ava, "connection_request", "Dana L. sent you a connection request", href="/connections", actor=self.dana)
        acc.notify(self.ava, "connection_request", "x", href="/connections", actor=self.ava)
        self.assertFalse(Notification.objects.filter(user=self.ava).exists())
        self.assertEqual(mail.outbox, [])

    def test_email_only_goes_to_bc_addresses(self):
        self.ava.email = "ava@gmail.com"
        self.ava.save()
        # Connection requests now reject non-BC accounts before notification delivery.
        # Exercise the delivery boundary directly to retain its independent guard.
        acc.notify(self.ava, "connection_request", "Dana L. sent you a connection request",
                   href="/connections", actor=self.dana)
        self.assertEqual(mail.outbox, [])


# ---------------------------------------------------------------- privacy

class PrivacyTests(NotificationTestBase):
    def test_only_first_name_and_last_initial(self):
        connect(self.dana, self.ava)
        acc.request_connection(self.dana, self.sam, note="see you at the game")
        t = msg.dm_with(self.dana, self.ava)
        msg.send(self.dana, t, "My dorm is Walsh 402, come by")
        texts = [n.text for n in Notification.objects.all()] + [m.subject + m.body for m in mail.outbox]
        self.assertTrue(texts)
        for text in texts:
            for private in ("Lopez", "Dana Lopez", "Secret bio", "Running", "Economics", "Walsh 402", "see you at the game"):
                self.assertNotIn(private, text)
        self.assertIn("Dana L. sent you a message", texts)


# ---------------------------------------------------------------- bell and access

class BellTests(NotificationTestBase):
    def test_bell_count_newest_first_and_open_marks_read(self):
        acc.request_connection(self.dana, self.ava)
        clock.advance(timedelta(minutes=1))
        acc.request_connection(self.sam, self.ava)
        self.client.force_login(self.ava)
        html = self.client.get("/connections").content.decode()
        self.assertIn('<span class="bell-count" aria-hidden="true">2</span>', html)
        self.assertIn('aria-label="Notifications, 2 unread"', html)
        self.assertLess(html.index("Sam K. sent you"), html.index("Dana L. sent you"))  # newest first

        newest = acc.recent_notifications(self.ava)[0]
        self.assertEqual(newest.actor, self.sam)
        r = self.client.get(f"/notifications/{newest.pk}/open")
        self.assertRedirects(r, "/connections", fetch_redirect_response=False)
        newest.refresh_from_db()
        self.assertTrue(newest.read)
        html = self.client.get("/connections").content.decode()
        self.assertIn('<span class="bell-count" aria-hidden="true">1</span>', html)

    def test_count_caps_at_nine_plus(self):
        for i in range(12):
            Notification.objects.create(user=self.ava, kind="connection_request", text=f"n{i}", meta="Connections", href="/connections")
        self.client.force_login(self.ava)
        self.assertIn('aria-hidden="true">9+</span>', self.client.get("/connections").content.decode())

    def test_cannot_open_or_mark_someone_elses(self):
        acc.request_connection(self.dana, self.ava)
        n = Notification.objects.get(user=self.ava)
        self.client.force_login(self.sam)
        r = self.client.get(f"/notifications/{n.pk}/open")
        self.assertRedirects(r, "/", fetch_redirect_response=False)
        self.client.post("/notifications/read-all", **AJAX)
        n.refresh_from_db()
        self.assertFalse(n.read)
        self.assertNotIn("Dana L. sent you", self.client.get("/connections").content.decode())

    def test_mark_all_read(self):
        acc.request_connection(self.dana, self.ava)
        acc.request_connection(self.sam, self.ava)
        self.client.force_login(self.ava)
        r = self.client.post("/notifications/read-all", **AJAX)
        self.assertTrue(r.json()["ok"])
        self.assertEqual(acc.unread_notification_count(self.ava), 0)
        self.assertNotIn("bell-count", self.client.get("/connections").content.decode())

    def test_blocked_senders_dont_count(self):
        acc.request_connection(self.dana, self.ava)
        acc.block(self.ava, self.dana)
        self.assertEqual(acc.unread_notification_count(self.ava), 0)
        self.assertEqual(acc.recent_notifications(self.ava), [])

    def test_signed_out_cannot_open(self):
        acc.request_connection(self.dana, self.ava)
        n = Notification.objects.get(user=self.ava)
        r = self.client.get(f"/notifications/{n.pk}/open")
        self.assertTrue(r["Location"].startswith("/welcome"))
        n.refresh_from_db()
        self.assertFalse(n.read)


# ---------------------------------------------------------------- throttled message emails

class MessageEmailTests(NotificationTestBase):
    def setUp(self):
        super().setUp()
        connect(self.dana, self.ava)
        connect(self.sam, self.ava)
        self.ava.notify_messages = "both"
        self.ava.save()
        self.dm_dana = msg.dm_with(self.dana, self.ava)
        self.dm_sam = msg.dm_with(self.sam, self.ava)

    def later(self, minutes=11):
        clock.advance(timedelta(minutes=minutes))

    def test_no_email_immediately_or_before_ten_minutes(self):
        msg.send(self.dana, self.dm_dana, "hey")
        self.assertEqual(mail.outbox, [])  # in-app only right now
        self.assertEqual(msg.send_unread_message_emails(), 0)
        self.later(9)
        self.assertEqual(msg.send_unread_message_emails(), 0)

    def test_unread_after_ten_minutes_grouped_by_sender_without_body(self):
        msg.send(self.dana, self.dm_dana, "first secret")
        msg.send(self.dana, self.dm_dana, "second secret")
        msg.send(self.sam, self.dm_sam, "third secret")
        self.later()
        self.assertEqual(msg.send_unread_message_emails(), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, ["ava@bc.edu"])
        self.assertEqual(email.subject, "You have 3 new messages on Turma")
        self.assertIn("You have 3 new messages", email.body)
        self.assertIn("2 messages from Dana L.", email.body)
        self.assertIn("1 message from Sam K.", email.body)
        self.assertNotIn("secret", email.body)

    def test_never_emailed_twice_and_new_messages_counted_fresh(self):
        msg.send(self.dana, self.dm_dana, "one")
        self.later()
        self.assertEqual(msg.send_unread_message_emails(), 1)
        self.assertEqual(msg.send_unread_message_emails(), 0)
        msg.send(self.dana, self.dm_dana, "two")
        self.later()
        self.assertEqual(msg.send_unread_message_emails(), 1)
        self.assertIn("1 message from Dana L.", mail.outbox[-1].body)

    def test_read_within_ten_minutes_means_no_email(self):
        msg.send(self.dana, self.dm_dana, "hey")
        self.later(5)
        msg.mark_read(self.ava, self.dm_dana)
        self.later(10)
        self.assertEqual(msg.send_unread_message_emails(), 0)

    def test_in_app_preference_gets_no_message_email(self):
        self.ava.notify_messages = "in_app"
        self.ava.save()
        msg.send(self.dana, self.dm_dana, "hey")
        self.later()
        self.assertEqual(msg.send_unread_message_emails(), 0)

    def test_email_only_preference_gets_email_but_no_bell(self):
        self.ava.notify_messages = "email"
        self.ava.save()
        msg.send(self.dana, self.dm_dana, "hey")
        self.assertFalse(Notification.objects.filter(user=self.ava).exists())
        self.later()
        self.assertEqual(msg.send_unread_message_emails(), 1)

    def test_muted_and_blocked_are_skipped(self):
        ThreadState.objects.filter(thread=self.dm_dana, user=self.ava).update(muted=True)
        ThreadState.objects.get_or_create(thread=self.dm_dana, user=self.ava, defaults={"muted": True})
        msg.send(self.dana, self.dm_dana, "muted")
        msg.send(self.sam, self.dm_sam, "blocked soon")
        acc.block(self.ava, self.sam)
        self.later()
        self.assertEqual(msg.send_unread_message_emails(), 0)

    def test_group_messages_are_included(self):
        connect(self.dana, self.sam)
        group = Thread.objects.create(kind="group", name="Study group", created_by=self.dana)
        group.participants.add(self.dana, self.sam, self.ava)
        msg.send(self.dana, group, "group hello")
        self.assertTrue(Notification.objects.filter(user=self.ava, text="Dana L. sent a message in Study group").exists())
        self.later()
        self.assertEqual(msg.send_unread_message_emails(), 1)
        self.assertIn("1 message from Dana L.", mail.outbox[0].body)

    def test_management_command(self):
        msg.send(self.dana, self.dm_dana, "hey")
        self.later()
        out = StringIO()
        call_command("send_message_emails", stdout=out, stderr=StringIO())
        self.assertIn("queued 1 message email.", out.getvalue())


# ---------------------------------------------------------------- upgrading old preferences

class PreferenceMigrationTests(TransactionTestCase):
    before = [("accounts", "0006_retire_feature_preferences")]
    after = [("accounts", "0007_notification_channels")]

    def setUp(self):
        super().setUp()
        executor = MigrationExecutor(connection)
        self.latest = executor.loader.graph.leaf_nodes()
        executor.migrate(self.before)
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(self.latest))

    def test_old_switches_become_channels(self):
        old = MigrationExecutor(connection).loader.project_state(self.before).apps.get_model("accounts", "User")
        rows = {
            "all-on": (True, True, True),
            "no-email": (True, True, False),
            "messages-off": (True, False, True),
        }
        for pk, (conn, msgs, email) in rows.items():
            old.objects.create(id=pk, username=pk, name=pk, pref_connection_requests=conn, pref_messages=msgs, pref_email=email)
        executor = MigrationExecutor(connection)
        executor.migrate(self.after)
        new = executor.loader.project_state(self.after).apps.get_model("accounts", "User")
        got = {u.pk: (u.notify_connection_requests, u.notify_messages) for u in new.objects.filter(pk__in=rows)}
        self.assertEqual(got, {
            "all-on": ("both", "both"),
            "no-email": ("in_app", "in_app"),
            "messages-off": ("both", "in_app"),
        })


# ---------------------------------------------------------------- review follow-ups

class EmailQueueTests(NotificationTestBase):
    """A failed connection-request email is kept, logged and retried instead of lost."""

    def test_failed_send_is_kept_logged_and_retried(self):
        self.ava.notify_connection_requests = "email"
        self.ava.save()
        with mock.patch("accounts.services.send_mail", side_effect=smtplib.SMTPException("server down")), \
             self.assertLogs("turma.notifications", level="ERROR") as logs:
            acc.request_connection(self.dana, self.ava)  # the request itself still succeeds
        self.assertTrue(Connection.objects.filter(from_user=self.dana, to_user=self.ava).exists())
        row = EmailLog.objects.get(to="ava@bc.edu")
        self.assertEqual((row.status, row.attempts), ("failed", 1))
        self.assertIn("server down", row.last_error)
        self.assertIn("Will retry", logs.output[0])
        self.assertEqual(mail.outbox, [])

        out, err = StringIO(), StringIO()
        call_command("send_notification_emails", stdout=out, stderr=err)
        row.refresh_from_db()
        self.assertEqual((row.status, row.attempts), ("sent", 2))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Dana L. sent you a connection request", mail.outbox[0].subject)
        self.assertIn("Retried 1 email", out.getvalue())

    def test_gives_up_after_max_attempts(self):
        with mock.patch("accounts.services.send_mail", side_effect=smtplib.SMTPException("nope")), \
             self.assertLogs("turma.notifications", level="ERROR") as logs:
            acc.request_connection(self.dana, self.ava)
            for _ in range(acc.EMAIL_MAX_ATTEMPTS + 2):
                acc.retry_pending_emails()
        row = EmailLog.objects.get(to="ava@bc.edu")
        self.assertEqual((row.status, row.attempts), ("failed", acc.EMAIL_MAX_ATTEMPTS))
        self.assertIn("Giving up", logs.output[-1])

    def test_email_rolled_back_with_its_transaction_is_never_sent(self):
        from django.db import transaction

        with self.assertRaises(RuntimeError), transaction.atomic():
            acc.request_connection(self.dana, self.ava)
            raise RuntimeError("request failed after the notification")
        self.assertEqual(mail.outbox, [])
        self.assertFalse(EmailLog.objects.exists())

    def test_a_row_is_sent_only_once(self):
        acc.request_connection(self.dana, self.ava)
        row = EmailLog.objects.get()
        self.assertFalse(acc.deliver_email(row.pk))  # already sent: claim fails
        self.assertEqual(acc.retry_pending_emails(), (0, 0))
        self.assertEqual(len(mail.outbox), 1)

    def test_abandoned_send_is_picked_up_later(self):
        row = EmailLog.objects.create(to="ava@bc.edu", subject="s", body="b", status="sending", claimed_at=clock.now())
        self.assertEqual(acc.retry_pending_emails(), (0, 0))  # another sender may still be on it
        clock.advance(acc.EMAIL_CLAIM_TIMEOUT + timedelta(minutes=1))
        self.assertEqual(acc.retry_pending_emails(), (1, 0))
        row.refresh_from_db()
        self.assertEqual(row.status, "sent")


class OverlappingRunTests(NotificationTestBase):
    """Two scheduled runs overlapping must not both email the same messages."""

    def setUp(self):
        super().setUp()
        connect(self.dana, self.ava)
        self.ava.notify_messages = "both"
        self.ava.save()
        self.dm = msg.dm_with(self.dana, self.ava)

    def test_second_run_starting_mid_run_sends_nothing_extra(self):
        msg.send(self.dana, self.dm, "hello")
        clock.advance(timedelta(minutes=11))
        real = msg._unread_for_email
        inner_ran = []

        def overlapping(me, cutoff):
            selected = real(me, cutoff)   # run A has selected the unread messages...
            if not inner_ran:
                inner_ran.append(None)
                inner_ran[0] = msg.send_unread_message_emails()  # ...when run B runs to completion
            return selected

        with mock.patch.object(msg, "_unread_for_email", side_effect=overlapping):
            outer = msg.send_unread_message_emails()
        self.assertEqual((inner_ran, outer), ([1], 0))
        self.assertEqual(len(mail.outbox), 1)

    def test_failed_message_email_is_retried_not_resent_as_new(self):
        msg.send(self.dana, self.dm, "hello")
        clock.advance(timedelta(minutes=11))
        with mock.patch("accounts.services.send_mail", side_effect=smtplib.SMTPException("down")), \
             self.assertLogs("turma.notifications", level="ERROR"):
            self.assertEqual(msg.send_unread_message_emails(), 1)
        self.assertEqual(mail.outbox, [])
        call_command("send_notification_emails", stdout=StringIO(), stderr=StringIO())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("1 message from Dana L.", mail.outbox[0].body)
        self.assertEqual(msg.send_unread_message_emails(), 0)

    def test_old_command_name_still_works(self):
        out = StringIO()
        call_command("send_message_emails", stdout=out, stderr=StringIO())
        self.assertIn("queued 0 message emails", out.getvalue())


class SanitizeMigrationTests(TransactionTestCase):
    """Message notifications created before the privacy rule lose their snippets on upgrade."""

    before = [("accounts", "0007_notification_channels"), ("messaging", "0004_threadstate_last_emailed_at")]
    after = [("accounts", "0010_sanitize_message_notifications")]

    def setUp(self):
        super().setUp()
        executor = MigrationExecutor(connection)
        self.latest = executor.loader.graph.leaf_nodes()
        executor.migrate(self.before)
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(self.latest))

    def test_snippets_are_removed(self):
        apps = MigrationExecutor(connection).loader.project_state(self.before).apps
        U, T, N = (apps.get_model(*m) for m in [("accounts", "User"), ("messaging", "Thread"), ("accounts", "Notification")])
        dana = U.objects.create(id="m-dana", username="m-dana", name="Dana L.")
        ava = U.objects.create(id="m-ava", username="m-ava", name="Ava M.")
        dm = T.objects.create(id="m-dm", kind="dm")
        group = T.objects.create(id="m-group", kind="group", name="Study group")
        common = dict(user=ava, kind="message", meta="Message")
        N.objects.create(id=1, text="Dana: “my room is Walsh 402”", href="/messages/m-dm", actor=dana, thread=dm, **common)
        N.objects.create(id=2, text="Dana: “group secret”", href="/messages/m-group", actor=dana, thread=group, **common)
        N.objects.create(id=3, text="Someone: “orphan secret”", href="/messages", **common)
        N.objects.create(id=4, user=ava, kind="connection_request", meta="Connections", href="/connections",
                         text="Dana L. sent you a connection request", actor=dana)

        executor = MigrationExecutor(connection)
        executor.migrate(self.after)
        N2 = executor.loader.project_state(self.after).apps.get_model("accounts", "Notification")
        self.assertEqual(dict(N2.objects.values_list("id", "text")), {
            1: "Dana L. sent you a message",
            2: "Dana L. sent a message in Study group",
            3: "You have a new message",
            4: "Dana L. sent you a connection request",
        })
