"""Connections MVP: relationship invariants, discovery, and privacy boundaries."""

from django.core import mail
from django.core.management import call_command, CommandError
from django.db import IntegrityError, connection, transaction
from django.test import override_settings
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase

from accounts import services as acc
from accounts.models import Connection, ConnectionRequestLog, Notification, User
from messaging import services as messaging_services

AJAX = {"HTTP_X_REQUESTED_WITH": "fetch"}


class ConnectionBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        for pk, name in (("ava", "Ava M."), ("dana", "Dana L."), ("sam", "Sam K.")):
            setattr(cls, pk, User.objects.create(
                id=pk, username=pk, email=f"{pk}@bc.edu", name=name, initials=pk[:1],
                class_year="2027", major="Economics", interests=["Running"],
                onboarding_complete=True, notify_connection_requests="in_app",
            ))

    def setUp(self):
        self.client.force_login(self.ava)


class RequestLifecycleTests(ConnectionBase):
    def test_database_rejects_reversed_pair(self):
        Connection.objects.create(from_user=self.ava, to_user=self.dana)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Connection.objects.create(from_user=self.dana, to_user=self.ava)

    def test_database_rejects_self_pair(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Connection.objects.create(from_user=self.ava, to_user=self.ava)

    def test_repeat_and_crossed_requests_use_one_relationship(self):
        first = acc.request_connection(self.ava, self.dana)
        repeated = acc.request_connection(self.ava, self.dana)
        self.assertEqual(first.pk, repeated.pk)
        self.assertEqual(ConnectionRequestLog.objects.filter(user=self.ava).count(), 1)
        crossed = acc.request_connection(self.dana, self.ava)
        self.assertEqual(crossed.pk, first.pk)
        self.assertEqual(Connection.objects.count(), 1)
        self.assertTrue(acc.are_connected(self.ava, self.dana))
        self.assertEqual(Notification.objects.filter(kind="connection_accepted").count(), 1)

    def test_accepting_cancelled_request_does_not_resurrect_it(self):
        stale = acc.request_connection(self.dana, self.ava)
        Connection.objects.filter(pk=stale.pk).delete()
        with self.assertRaises(acc.ServiceError):
            acc.accept_connection(self.ava, stale)
        self.assertFalse(Connection.objects.exists())
        self.assertFalse(Notification.objects.filter(kind="connection_accepted").exists())

    def test_accepting_blocked_request_does_not_resurrect_it(self):
        stale = acc.request_connection(self.dana, self.ava)
        acc.block(self.ava, self.dana)
        with self.assertRaises(acc.ServiceError):
            acc.accept_connection(self.ava, stale)
        self.assertFalse(Connection.objects.exists())

    def test_stale_accept_does_not_notify_twice(self):
        request = acc.request_connection(self.dana, self.ava)
        stale = Connection.objects.get(pk=request.pk)
        acc.accept_connection(self.ava, request)
        with self.assertRaises(acc.ServiceError):
            acc.accept_connection(self.ava, stale)
        self.assertEqual(Notification.objects.filter(kind="connection_accepted").count(), 1)

    def test_sender_and_third_party_cannot_accept_or_decline(self):
        request = acc.request_connection(self.ava, self.dana)
        for actor in (self.ava, self.sam):
            self.client.force_login(actor)
            for verb in ("accept", "decline"):
                response = self.client.post(f"/connections/{request.pk}/{verb}", **AJAX)
                self.assertEqual(response.status_code, 400)
        request.refresh_from_db()
        self.assertEqual(request.status, "pending")

    def test_recipient_cannot_cancel_senders_request(self):
        request = acc.request_connection(self.dana, self.ava)
        response = self.client.post(f"/connections/{request.pk}/cancel", **AJAX)
        self.assertEqual(response.status_code, 400)
        self.assertTrue(Connection.objects.filter(pk=request.pk).exists())

    def test_decline_and_cancel_create_no_actor_notification(self):
        request = acc.request_connection(self.dana, self.ava)
        acc.decline_connection(self.ava, request)
        self.assertFalse(Notification.objects.filter(user=self.dana).exists())
        request = acc.request_connection(self.ava, self.sam)
        before = Notification.objects.count()
        acc.cancel_connection(self.ava, request)
        self.assertEqual(Notification.objects.count(), before)
        self.assertEqual(mail.outbox, [])

    def test_post_only_and_signed_out_actions_do_not_mutate(self):
        self.assertEqual(self.client.get("/people/dana/connect").status_code, 405)
        self.client.logout()
        self.assertEqual(self.client.post("/people/dana/connect").status_code, 302)
        self.assertFalse(Connection.objects.exists())


@override_settings(DEBUG=True)
class DemoStudentTests(ConnectionBase):
    def setUp(self):
        super().setUp()
        self.demo = User.objects.create_user(
            username="demo.student@bc.edu", email="demo.student@bc.edu",
            name="Demo Student", initials="DS", class_year="2029",
            major="Computer Science", onboarding_complete=True, is_demo=True,
        )

    def test_demo_student_is_prioritized_in_local_suggestions(self):
        suggestions = acc.suggest_people(self.ava)
        self.assertEqual(suggestions[0].user, self.demo)
        self.assertIn("Demo student", suggestions[0].reason)
        self.assertContains(self.client.get("/connections"), "Demo student")

    def test_connect_action_reports_demo_as_accepted(self):
        response = self.client.post(f"/people/{self.demo.pk}/connect", **AJAX)
        self.assertEqual(response.json()["state"], "connected")
        self.assertIn("accepted", response.json()["toast"].lower())

    def test_requesting_demo_student_accepts_immediately_and_allows_messaging(self):
        connection_request = acc.request_connection(self.ava, self.demo)
        connection_request.refresh_from_db()
        self.assertEqual(connection_request.status, Connection.ACCEPTED)
        self.assertTrue(acc.are_connected(self.ava, self.demo))
        thread = messaging_services.dm_with(self.ava, self.demo)
        self.assertTrue(messaging_services.can_send(self.ava, thread)[0])

    @override_settings(DEBUG=False)
    def test_demo_student_behaves_like_a_regular_student_outside_debug(self):
        self.assertNotIn(self.demo, [s.user for s in acc.suggest_people(self.ava)])
        connection_request = acc.request_connection(self.ava, self.demo)
        self.assertEqual(connection_request.status, Connection.PENDING)


class DemoStudentCommandTests(TestCase):
    @override_settings(DEBUG=True)
    def test_command_creates_a_labeled_bc_demo_student_idempotently(self):
        call_command("create_demo_student")
        call_command("create_demo_student")
        demo = User.objects.get(pk="u_demo_student")
        self.assertEqual(demo.email, "demo.student@bc.edu")
        self.assertTrue(demo.is_demo)
        self.assertTrue(demo.onboarding_complete)
        self.assertEqual(User.objects.filter(is_demo=True).count(), 1)

    @override_settings(DEBUG=False)
    def test_command_refuses_to_create_demo_student_outside_debug(self):
        with self.assertRaises(CommandError):
            call_command("create_demo_student")


class ConnectionMigrationTests(TransactionTestCase):
    def test_upgrade_preserves_accepted_pair_and_rollback_preserves_valid_data(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        before = [("accounts", "0007_notification_channels")]
        executor.migrate(before)
        apps = executor.loader.project_state(before).apps
        OldUser = apps.get_model("accounts", "User")
        OldConnection = apps.get_model("accounts", "Connection")
        a = OldUser.objects.create(id="a", username="a", name="A.")
        b = OldUser.objects.create(id="b", username="b", name="B.")
        OldConnection.objects.create(from_user=a, to_user=b)
        accepted = OldConnection.objects.create(from_user=b, to_user=a, status="accepted", note="keep me")
        OldConnection.objects.create(from_user=a, to_user=a)
        after = [("accounts", "0008_connection_invariants")]
        MigrationExecutor(connection).migrate(after)
        self.assertEqual(list(Connection.objects.values_list("pk", "status", "note")),
                         [(accepted.pk, "accepted", "keep me")])
        MigrationExecutor(connection).migrate(before)
        self.assertEqual(OldConnection.objects.count(), 1)



class DiscoveryPrivacyTests(ConnectionBase):
    def test_search_and_suggestions_exclude_ineligible_students(self):
        for field, value in (("is_active", False), ("is_staff", True), ("email", "dana@gmail.com")):
            with self.subTest(field=field):
                original = getattr(self.dana, field)
                setattr(self.dana, field, value)
                self.dana.save()
                search = self.client.get("/connections?q=dana", **AJAX).json()["html"]
                self.assertNotIn('/people/dana/connect', search)
                self.assertNotIn(self.dana.pk, [s.user.pk for s in acc.suggest_people(self.ava)])
                setattr(self.dana, field, original)
                self.dana.save()

    def test_connect_rejects_ineligible_targets(self):
        for field, value in (("is_active", False), ("is_staff", True), ("email", "dana@gmail.com")):
            with self.subTest(field=field):
                original = getattr(self.dana, field)
                setattr(self.dana, field, value)
                self.dana.save()
                with self.assertRaises(acc.ServiceError):
                    acc.request_connection(self.ava, self.dana)
                self.assertFalse(Connection.objects.exists())
                setattr(self.dana, field, original)
                self.dana.save()

    def test_inactive_sender_cannot_be_accepted(self):
        request = acc.request_connection(self.dana, self.ava)
        User.objects.filter(pk=self.dana.pk).update(is_active=False)
        with self.assertRaises(acc.ServiceError):
            acc.accept_connection(self.ava, request)
        request.refresh_from_db()
        self.assertEqual(request.status, "pending")

    def test_private_or_unknown_fields_stay_hidden_after_acceptance(self):
        acc.accept_connection(self.ava, acc.request_connection(self.dana, self.ava))
        for level in ("private", "unknown"):
            with self.subTest(level=level):
                self.dana.privacy_bio_interests = level
                self.dana.privacy_major_minor = level
                self.dana.bio = "Private running route"
                self.dana.major = "Secret major"
                self.dana.save()
                self.assertFalse(acc.can_see_bio(self.ava, self.dana))
                self.assertFalse(acc.can_see_major(self.ava, self.dana))
                self.assertNotIn("Secret major", acc.reason_line(self.ava, self.dana))
                self.assertTrue(acc.can_see_bio(self.dana, self.dana))
                html = self.client.get("/connections?q=dana", **AJAX).json()["html"]
                self.assertNotIn("Secret major", html)
                self.assertNotIn("Private running route", html)
                self.assertNotIn("dana@bc.edu", html)

    def test_blocked_self_pending_and_connected_are_not_suggested(self):
        acc.request_connection(self.ava, self.dana)
        acc.block(self.ava, self.sam)
        self.assertEqual(acc.suggest_people(self.ava), [])
        self.assertNotIn('/people/sam/', self.client.get('/connections?q=sam', **AJAX).json()['html'])
        self.assertNotIn('/people/ava/', self.client.get('/connections?q=ava', **AJAX).json()['html'])
        acc.accept_connection(self.dana, acc.connection_with(self.ava, self.dana))
        self.assertEqual(acc.suggest_people(self.ava), [])

    def test_hidden_interests_and_major_do_not_change_suggestion_membership_or_rank(self):
        self.dana.class_year = "2028"
        self.dana.privacy_bio_interests = "connections"
        self.dana.privacy_major_minor = "connections"
        self.dana.save()
        self.sam.delete()
        for recommend in (acc.suggest_people, acc.onboarding_people):
            with self.subTest(recommend=recommend.__name__):
                self.assertEqual(recommend(self.ava, by="interest"), [])
                before = recommend(self.ava, by="all")
                self.dana.interests = ["Chess"]
                self.dana.major = "Chemistry"
                self.dana.save()
                after = recommend(self.ava, by="all")
                def scores(rows):
                    suggestions = [row[0] if isinstance(row, tuple) else row for row in rows]
                    return [(row.user.pk, row.score) for row in suggestions]
                self.assertEqual(scores(before), scores(after))
                self.dana.interests = ["Running"]
                self.dana.major = "Economics"
                self.dana.save()


class SQLiteConcurrencyTests(TestCase):
    def test_file_backed_concurrent_requests_and_acceptance(self):
        # An isolated process provides a file-backed database; the default Django
        # in-memory test DB uses different locking and misses read-to-write upgrades.
        import subprocess
        import sys
        from pathlib import Path

        probe = Path(__file__).resolve().parent.parent / "tests" / "sqlite_connections_probe.py"
        result = subprocess.run([sys.executable, str(probe)], capture_output=True, text=True, timeout=45)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
