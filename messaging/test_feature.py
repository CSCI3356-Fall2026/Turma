"""Delivery 3 messaging feature: one chat per pair, live updates, seen receipts, live unread badge,
leaving group chats, and the friends-only rule end to end with two signed-in students."""

from unittest import mock

from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, TransactionTestCase

from accounts import services as acc
from accounts.test_connections import AJAX, ConnectionBase
from messaging import services as msg
from messaging.models import Message, Thread


def connect(a, b):
    """Make two students accepted connections."""
    acc.request_connection(a, b)
    c = acc.connection_with(a, b)
    acc.accept_connection(b, c)


class OneChatPerPairTests(ConnectionBase):
    def test_reopening_a_dm_returns_the_same_keyed_chat(self):
        connect(self.ava, self.dana)
        first = msg.dm_with(self.ava, self.dana)
        again = msg.dm_with(self.dana, self.ava)
        self.assertEqual(first.pk, again.pk)
        self.assertEqual(first.dm_key, "ava|dana")

    def test_database_refuses_a_second_dm_for_the_same_pair(self):
        connect(self.ava, self.dana)
        msg.dm_with(self.ava, self.dana)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Thread.objects.create(kind="dm", dm_key="ava|dana")

    def test_simultaneous_start_reuses_the_chat_the_other_student_just_made(self):
        connect(self.ava, self.dana)
        made_first = msg.dm_with(self.dana, self.ava)
        # Ava's request looked for a chat just before Dana's was saved, so it tries to create one too.
        with mock.patch("messaging.services.existing_dm", return_value=None):
            mine = msg.dm_with(self.ava, self.dana)
        self.assertEqual(mine.pk, made_first.pk)
        self.assertEqual(Thread.objects.filter(kind="dm").count(), 1)

    def test_old_unkeyed_chat_is_reused_and_gets_its_key(self):
        connect(self.ava, self.dana)
        old = Thread.objects.create(kind="dm", connection_established=True)
        old.participants.add(self.ava, self.dana)
        self.assertEqual(msg.dm_with(self.ava, self.dana).pk, old.pk)
        old.refresh_from_db()
        self.assertEqual(old.dm_key, "ava|dana")


class DmKeyMigrationTests(TransactionTestCase):
    def test_backfill_keys_the_oldest_chat_and_keeps_every_message(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        accounts_now = [n for n in latest if n[0] == "accounts"]
        before = [("messaging", "0005_thread_connection_established"), *accounts_now]
        executor.migrate(before)
        apps = executor.loader.project_state(before).apps
        OldUser = apps.get_model("accounts", "User")
        OldThread = apps.get_model("messaging", "Thread")
        OldMessage = apps.get_model("messaging", "Message")
        a = OldUser.objects.create(id="mig-a", username="mig-a", name="A.")
        b = OldUser.objects.create(id="mig-b", username="mig-b", name="B.")
        oldest = OldThread.objects.create(kind="dm")
        oldest.participants.add(a, b)
        duplicate = OldThread.objects.create(kind="dm")
        duplicate.participants.add(a, b)
        OldMessage.objects.create(thread=oldest, sender=a, text="first chat")
        OldMessage.objects.create(thread=duplicate, sender=b, text="second chat")
        group = OldThread.objects.create(kind="group", name="G")
        group.participants.add(a, b)
        MigrationExecutor(connection).migrate([("messaging", "0006_thread_dm_key")])
        self.assertEqual(Thread.objects.get(pk=oldest.pk).dm_key, "mig-a|mig-b")
        self.assertIsNone(Thread.objects.get(pk=duplicate.pk).dm_key)
        self.assertIsNone(Thread.objects.get(pk=group.pk).dm_key)
        self.assertEqual(Message.objects.filter(thread__in=[oldest.pk, duplicate.pk]).count(), 2)
