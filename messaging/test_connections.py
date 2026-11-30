"""Two-student acceptance, messaging, removal and reconnection contracts."""

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, TransactionTestCase

from accounts import services as acc
from accounts.test_connections import AJAX, ConnectionBase
from messaging import services as msg
from messaging.models import Message, Thread, ThreadState


class ConnectionMessagingTests(ConnectionBase):
    def test_never_connected_thread_hides_contents_and_does_not_mark_read(self):
        thread = Thread.objects.create(kind="dm")
        thread.participants.add(self.ava, self.dana)
        Message.objects.create(thread=thread, sender=self.dana, text="Unshared contents")
        acc.request_connection(self.ava, self.dana)
        response = self.client.get(f"/messages/{thread.pk}")
        self.assertContains(response, "You’re not connected")
        self.assertNotContains(response, "Unshared contents")
        self.assertNotContains(response, 'placeholder="Message"')
        self.assertNotContains(self.client.get("/messages"), "Unshared contents")
        self.assertFalse(ThreadState.objects.filter(thread=thread, user=self.ava).exists())

    def test_missing_blocked_and_unconnected_dm_targets_share_one_error(self):
        acc.block(self.ava, self.sam)
        responses = [self.client.post(f"/people/{pk}/dm", **AJAX) for pk in ("missing", "sam", "dana")]
        self.assertEqual([r.status_code for r in responses], [400, 400, 400])
        self.assertEqual(len({r.json()["error"] for r in responses}), 1)
        self.assertFalse(Thread.objects.exists())

    def test_blocked_connection_cannot_create_dm_or_group_even_if_relationship_remains(self):
        acc.accept_connection(self.ava, acc.request_connection(self.dana, self.ava))
        acc.accept_connection(self.ava, acc.request_connection(self.sam, self.ava))
        self.ava.blocked.add(self.dana)  # permissions cannot assume the block's cleanup already ran
        with self.assertRaises(acc.ServiceError):
            msg.dm_with(self.ava, self.dana)
        with self.assertRaises(acc.ServiceError):
            msg.start_chat(self.ava, "group", [self.dana.pk, self.sam.pk], "Study")
        self.assertFalse(Thread.objects.exists())

    def test_inactive_connection_cannot_receive_a_new_message(self):
        acc.accept_connection(self.ava, acc.request_connection(self.dana, self.ava))
        thread = msg.dm_with(self.ava, self.dana)
        self.dana.is_active = False
        self.dana.save()
        with self.assertRaises(acc.ServiceError):
            msg.send(self.ava, thread, "Do not deliver")
        self.assertFalse(Message.objects.exists())

    def test_remove_then_reconnect_preserves_thread_for_both_students(self):
        recipient = Client()
        recipient.force_login(self.dana)
        self.client.post("/people/dana/connect", **AJAX)
        recipient.post("/people/ava/accept", **AJAX)
        thread = msg.dm_with(self.ava, self.dana)
        msg.send(self.ava, thread, "Keep this history")
        self.client.post("/people/dana/remove", **AJAX)
        for client in (self.client, recipient):
            response = client.get(f"/messages/{thread.pk}")
            self.assertContains(response, "Keep this history")
            self.assertContains(response, "Connect again to message")
            self.assertNotContains(response, 'placeholder="Message"')
            self.assertEqual(client.post(f"/messages/{thread.pk}/send", {"text": "forbidden"}, **AJAX).status_code, 400)
        self.assertContains(self.client.get(f"/messages/{thread.pk}"), 'action="/people/dana/connect"')
        self.client.post("/people/dana/connect", **AJAX)
        self.assertContains(self.client.get(f"/messages/{thread.pk}"), 'action="/people/dana/cancel"')
        self.assertContains(recipient.get(f"/messages/{thread.pk}"), 'action="/people/ava/accept"')
        self.assertEqual(recipient.post(f"/messages/{thread.pk}/send", {"text": "still forbidden"}, **AJAX).status_code, 400)
        recipient.post("/people/ava/accept", **AJAX)
        reopened = self.client.post("/people/dana/dm", **AJAX)
        self.assertEqual(reopened.json()["redirect"], f"/messages/{thread.pk}")
        self.assertEqual(Thread.objects.count(), 1)
        self.assertContains(self.client.get(f"/messages/{thread.pk}"), 'placeholder="Message"')
        self.assertTrue(recipient.post(f"/messages/{thread.pk}/send", {"text": "Reconnected"}, **AJAX).json()["ok"])
        self.assertEqual(Message.objects.filter(thread=thread).count(), 2)

    def test_pending_request_does_not_unlock_new_chat_or_profile_details(self):
        self.dana.privacy_bio_interests = "connections"
        self.dana.bio = "Connections only route"
        self.dana.save()
        self.client.post("/people/dana/connect", **AJAX)
        self.assertNotContains(self.client.get("/u/dana"), "Connections only route")
        response = self.client.post("/messages/new", {"kind": "dm", "users": ["dana"]}, **AJAX)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Thread.objects.exists())
        acc.accept_connection(self.dana, acc.connection_with(self.ava, self.dana))
        self.assertContains(self.client.get("/u/dana"), "Connections only route")


class ThreadHistoryMigrationTests(TransactionTestCase):
    def test_existing_removed_dm_history_survives_upgrade_and_rollback(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        before = [("accounts", "0008_connection_invariants"), ("messaging", "0004_threadstate_last_emailed_at")]
        executor.migrate(before)
        apps = executor.loader.project_state(before).apps
        OldUser = apps.get_model("accounts", "User")
        OldThread = apps.get_model("messaging", "Thread")
        OldMessage = apps.get_model("messaging", "Message")
        a = OldUser.objects.create(id="old-a", username="old-a", name="A.")
        b = OldUser.objects.create(id="old-b", username="old-b", name="B.")
        thread = OldThread.objects.create(kind="dm")
        thread.participants.add(a, b)
        OldMessage.objects.create(thread=thread, sender=a, text="Keep old history")
        at_0005 = [("messaging", "0005_thread_connection_established")]
        MigrationExecutor(connection).migrate(at_0005)
        apps0005 = MigrationExecutor(connection).loader.project_state(at_0005).apps
        self.assertTrue(apps0005.get_model("messaging", "Thread").objects.get(pk=thread.pk).connection_established)
        self.assertEqual(apps0005.get_model("messaging", "Message").objects.get(thread_id=thread.pk).text, "Keep old history")
        MigrationExecutor(connection).migrate(before)
        self.assertEqual(OldMessage.objects.get(thread_id=thread.pk).text, "Keep old history")
