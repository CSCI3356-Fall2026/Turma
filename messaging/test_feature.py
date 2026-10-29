"""Delivery 3 messaging feature: one chat per pair, live updates, delivered / read status, live unread badge,
leaving group chats, and the friends-only rule end to end with two signed-in students."""

from unittest import mock

from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, TransactionTestCase

from accounts import services as acc
from accounts.models import User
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


class LiveUpdateTests(ConnectionBase):
    def setUp(self):
        super().setUp()
        connect(self.ava, self.dana)
        self.t = msg.dm_with(self.ava, self.dana)
        self.dana_client = Client()
        self.dana_client.force_login(self.dana)

    def poll(self, client, after=0, visible="1"):
        return client.get(f"/messages/{self.t.pk}/poll", {"after": after, "visible": visible}, **AJAX)

    def test_new_message_reaches_the_other_student_without_reloading(self):
        m = msg.send(self.ava, self.t, "Lunch at Lower?")
        d = self.poll(self.dana_client).json()
        self.assertTrue(d["ok"])
        self.assertIn("Lunch at Lower?", d["html"])
        self.assertIn(f'data-id="{m.pk}"', d["html"])
        self.assertEqual(d["last"], m.pk)
        self.assertTrue(d["can_send"])
        # Nothing new after the last one shown.
        self.assertEqual(self.poll(self.dana_client, after=m.pk).json()["html"], "")

    def test_visible_poll_marks_read_and_hidden_poll_does_not(self):
        msg.send(self.ava, self.t, "Are you around?")
        self.assertEqual(self.poll(self.dana_client, visible="0").json()["unread_threads"], 1)
        self.assertEqual(msg.unread_count(self.dana, self.t), 1)
        self.assertEqual(self.poll(self.dana_client, visible="1").json()["unread_threads"], 0)
        self.assertEqual(msg.unread_count(self.dana, self.t), 0)

    def test_same_day_update_adds_no_extra_day_label(self):
        first = msg.send(self.ava, self.t, "one")
        msg.send(self.ava, self.t, "two")
        html = self.poll(self.dana_client, after=first.pk).json()["html"]
        self.assertIn("two", html)
        self.assertNotIn("Today", html)

    def test_seen_appears_when_the_other_student_reads_and_clears_on_a_new_message(self):
        msg.send(self.ava, self.t, "Seen this?")
        self.assertFalse(self.poll(self.client).json()["seen"])
        self.dana_client.get(f"/messages/{self.t.pk}")  # Dana opens the chat
        self.assertTrue(self.poll(self.client).json()["seen"])
        msg.send(self.ava, self.t, "And this?")
        self.assertFalse(self.poll(self.client).json()["seen"])

    def test_removing_the_connection_turns_the_open_chat_read_only(self):
        msg.send(self.ava, self.t, "before")
        acc.remove_connection(self.ava, self.dana)
        d = self.poll(self.dana_client).json()
        self.assertFalse(d["can_send"])
        self.assertIn("before", d["html"])  # established history stays readable

    def test_outsiders_and_blocked_students_cannot_poll(self):
        sam = Client()
        sam.force_login(self.sam)
        self.assertEqual(sam.get(f"/messages/{self.t.pk}/poll", **AJAX).status_code, 404)
        acc.block(self.dana, self.ava)
        self.assertEqual(self.poll(self.dana_client).status_code, 404)

    def test_chat_never_established_returns_nothing(self):
        pending = Thread.objects.create(kind="dm", dm_key="ava|sam")
        pending.participants.add(self.ava, self.sam)
        Message.objects.create(thread=pending, sender=self.sam, text="hidden")
        d = self.client.get(f"/messages/{pending.pk}/poll", **AJAX).json()
        self.assertEqual(d["html"], "")
        self.assertFalse(d["can_send"])

    def test_thread_page_sets_up_live_updates(self):
        m = msg.send(self.dana, self.t, "hi")
        r = self.client.get(f"/messages/{self.t.pk}")
        self.assertContains(r, f'data-url="/messages/{self.t.pk}/poll" data-after="{m.pk}" data-can-send="1"')
        self.assertContains(r, f'data-id="{m.pk}"')

    def test_unread_endpoint_counts_chats(self):
        msg.send(self.ava, self.t, "ping")
        self.assertEqual(self.dana_client.get("/messages/unread", **AJAX).json()["threads"], 1)
        self.assertEqual(self.client.get("/messages/unread", **AJAX).json()["threads"], 0)


class LeaveGroupTests(ConnectionBase):
    def setUp(self):
        super().setUp()
        connect(self.ava, self.dana)
        connect(self.ava, self.sam)
        self.g = msg.start_chat(self.ava, "group", [self.dana.pk, self.sam.pk], name="Study group")

    def test_member_leaves_and_the_others_see_a_note(self):
        dana = Client()
        dana.force_login(self.dana)
        r = dana.post(f"/messages/{self.g.pk}/leave", **AJAX)
        self.assertTrue(r.json()["ok"])
        self.assertFalse(msg.is_participant(self.dana, self.g))
        note = Message.objects.filter(thread=self.g, system="left").get()
        self.assertEqual(note.text, f"{self.dana.name} left the group")
        self.assertContains(self.client.get(f"/messages/{self.g.pk}"), f"{self.dana.name} left the group")
        # Dana can no longer open or poll it.
        self.assertEqual(dana.get(f"/messages/{self.g.pk}").status_code, 404)
        self.assertEqual(dana.get(f"/messages/{self.g.pk}/poll", **AJAX).status_code, 404)

    def test_creator_leaving_hands_the_group_to_the_next_member(self):
        self.client.post(f"/messages/{self.g.pk}/leave", **AJAX)
        self.g.refresh_from_db()
        self.assertIn(self.g.created_by_id, {self.dana.pk, self.sam.pk})
        self.assertFalse(msg.is_participant(self.ava, self.g))

    def test_group_with_one_person_left_is_removed(self):
        self.client.post(f"/messages/{self.g.pk}/leave", **AJAX)
        dana = Client()
        dana.force_login(self.dana)
        dana.post(f"/messages/{self.g.pk}/leave", **AJAX)
        self.assertFalse(Thread.objects.filter(pk=self.g.pk).exists())

    def test_direct_chats_cannot_be_left_and_outsiders_get_404(self):
        dm = msg.dm_with(self.ava, self.dana)
        self.assertFalse(self.client.post(f"/messages/{dm.pk}/leave", **AJAX).json()["ok"])
        self.assertTrue(msg.is_participant(self.ava, dm))
        outsider = User.objects.create(
            id="zed", username="zed", email="zed@bc.edu", name="Zed P.", initials="z",
            class_year="2027", major="Economics", interests=["Running"], onboarding_complete=True,
        )
        c = Client()
        c.force_login(outsider)
        self.assertEqual(c.post(f"/messages/{self.g.pk}/leave", **AJAX).status_code, 404)

    def test_group_menu_offers_leave(self):
        self.assertContains(self.client.get(f"/messages/{self.g.pk}"), f'action="/messages/{self.g.pk}/leave"')


class ReceiptTests(ConnectionBase):
    """Delivered / Read under my latest message in a direct chat."""

    def setUp(self):
        super().setUp()
        connect(self.ava, self.dana)
        self.t = msg.dm_with(self.ava, self.dana)
        self.dana_client = Client()
        self.dana_client.force_login(self.dana)

    def poll(self, client):
        return client.get(f"/messages/{self.t.pk}/poll", {"after": 0, "visible": "1"}, **AJAX).json()

    def test_delivered_then_read_then_delivered_again(self):
        r = self.client.post(f"/messages/{self.t.pk}/send", {"text": "On my way"}, **AJAX).json()
        self.assertEqual(r["receipt"], "Delivered")
        self.assertEqual(self.poll(self.client)["receipt"], "Delivered")
        self.dana_client.get(f"/messages/{self.t.pk}")  # Dana opens the chat
        self.assertEqual(self.poll(self.client)["receipt"], "Read")
        self.assertContains(self.client.get(f"/messages/{self.t.pk}"), ">Read</div>")
        msg.send(self.ava, self.t, "Running 5 late")
        self.assertEqual(self.poll(self.client)["receipt"], "Delivered")

    def test_no_status_on_the_other_students_message_or_in_groups(self):
        msg.send(self.dana, self.t, "hi")
        self.assertEqual(self.poll(self.client)["receipt"], "")
        connect(self.ava, self.sam)
        g = msg.start_chat(self.ava, "group", [self.dana.pk, self.sam.pk], name="Trip")
        msg.send(self.ava, g, "hello all")
        self.assertEqual(msg.receipt(self.ava, g), "")
