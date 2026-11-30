"""Upgrade proof: feature retirement must not cascade into retained student data."""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class ProjectResetMigrationTests(TransactionTestCase):
    old_targets = [
        ("accounts", "0005_update_majors_and_minors"),
        ("messaging", "0002_thread_created_by"),
        ("feed", "0001_initial"),
        ("clubs", "0001_initial"),
        ("events", "0001_initial"),
        ("market", "0001_initial"),
    ]

    def setUp(self):
        super().setUp()
        executor = MigrationExecutor(connection)
        self.latest = executor.loader.graph.leaf_nodes()
        executor.migrate(self.old_targets)
        self.apps = executor.loader.project_state(self.old_targets).apps
        self.addCleanup(self.restore_latest)

    def restore_latest(self):
        MigrationExecutor(connection).migrate(self.latest)

    def test_upgrade_preserves_conversations_and_student_posts(self):
        def model(app, name):
            return self.apps.get_model(app, name)

        User = model("accounts", "User")
        alice = User.objects.create(id="reset-alice", username="reset-alice", name="Alice", reply_minutes=7)
        bob = User.objects.create(id="reset-bob", username="reset-bob", name="Bob")
        carol = User.objects.create(id="reset-carol", username="reset-carol", name="Carol")
        club = model("clubs", "Club").objects.create(id="reset-club", name="Club", initials="CL")
        model("clubs", "Membership").objects.create(club=club, user=bob)
        model("clubs", "Membership").objects.create(club=club, user=carol, role="officer")
        listing = model("market", "Listing").objects.create(id="reset-listing", title="Book", seller=alice, price=10)
        Thread = model("messaging", "Thread")
        market = Thread.objects.create(id="reset-market", kind="market", listing=listing, name="Book chat", created_by=alice)
        market.participants.add(alice, bob)
        group = Thread.objects.create(id="reset-group", kind="club", club=club, name="Club chat", created_by=carol)
        group.participants.add(alice)
        inquiry = Thread.objects.create(id="reset-inquiry", kind="club", club=club, inquiry=True, name="Question")
        inquiry.participants.add(alice, carol)
        moment = timezone.now()
        Message = model("messaging", "Message")
        messages = [Message.objects.create(thread=thread, sender=alice, text="Historical text", system="sold", rating_for=bob, rated=True, created_at=moment) for thread in (market, group, inquiry)]
        model("messaging", "ThreadState").objects.create(thread=group, user=bob, last_read_at=moment, muted=True, last_notified_at=moment)
        model("messaging", "ThreadState").objects.create(thread=market, user=bob, last_read_at=None)
        Notification = model("accounts", "Notification")
        notice = Notification.objects.create(user=bob, kind="market_inquiry", text="Message text", meta="Market", href="/market/reset-listing/", thread=market, seen=True, read=True)
        club_notice = Notification.objects.create(user=bob, kind="message", text="Club message", meta="Message", href="/messages/reset-group/", thread=group, club=club)
        Notification.objects.create(user=bob, kind="club_update", text="Retired", meta="Club", href="/clubs/reset-club/", club=club)
        Notification.objects.create(user=bob, kind="event_reminder", text="Retired", meta="Event", href="/events/reset-event/")
        Notification.objects.create(user=bob, kind="message", text="Dead link", meta="Message", href="/market/reset-listing/")
        event = model("events", "Event").objects.create(id="reset-event", title="Event", start=moment, end=moment, host_user=alice)
        Post = model("feed", "Post")
        post = Post.objects.create(id="reset-post", author_user=alice, event=event, club=club, body="Student post", media_file="posts/example.jpg", like_count_base=3, comment_count_base=2)
        post.liked_by.add(bob)
        model("feed", "PostComment").objects.create(post=post, author=bob, text="Keep comment")
        Post.objects.create(id="reset-club-post", author_club=club, body="Club only")
        executor = MigrationExecutor(connection)
        executor.migrate(self.latest)
        new = executor.loader.project_state(self.latest).apps
        Thread = new.get_model("messaging", "Thread")
        self.assertEqual(Thread.objects.get(pk=market.pk).kind, "dm")
        self.assertEqual(Thread.objects.get(pk=group.pk).kind, "group")
        self.assertEqual(Thread.objects.get(pk=inquiry.pk).kind, "group")
        self.assertEqual(set(Thread.objects.get(pk=group.pk).participants.values_list("pk", flat=True)), {alice.pk, bob.pk, carol.pk})
        self.assertEqual(set(Thread.objects.get(pk=inquiry.pk).participants.values_list("pk", flat=True)), {alice.pk, carol.pk})
        self.assertEqual(set(Thread.objects.get(pk=market.pk).participants.values_list("pk", flat=True)), {alice.pk, bob.pk})
        self.assertEqual(Thread.objects.get(pk=group.pk).created_by_id, carol.pk)
        self.assertEqual(Thread.objects.get(pk=market.pk).name, "Book chat")
        Message = new.get_model("messaging", "Message")
        self.assertEqual(set(Message.objects.filter(pk__in=[m.pk for m in messages]).values_list("text", flat=True)), {"Historical text"})
        self.assertEqual(Message.objects.count(), 3)
        for message in Message.objects.all():
            self.assertEqual(message.created_at, moment)
            self.assertEqual(message.sender_id, alice.pk)
            self.assertEqual(message.system, "sold")
            self.assertEqual(message.rating_for_id, bob.pk)
            self.assertTrue(message.rated)
        state = new.get_model("messaging", "ThreadState").objects.get(thread_id=group.pk, user_id=bob.pk)
        self.assertEqual(state.last_read_at, moment)
        self.assertEqual(state.last_notified_at, moment)
        self.assertTrue(state.muted)
        self.assertIsNone(new.get_model("messaging", "ThreadState").objects.get(thread_id=market.pk).last_read_at)
        notices = new.get_model("accounts", "Notification").objects
        converted = notices.get(pk=notice.pk)
        self.assertEqual(converted.kind, "message")
        self.assertEqual(converted.thread_id, market.pk)
        self.assertEqual(converted.href, f"/messages/{market.pk}")
        self.assertTrue(converted.seen and converted.read)
        self.assertEqual(notices.get(pk=club_notice.pk).thread_id, group.pk)
        self.assertEqual(notices.get(pk=club_notice.pk).href, f"/messages/{group.pk}")
        self.assertEqual(notices.count(), 2)
        post = new.get_model("feed", "Post").objects.get(pk=post.pk)
        self.assertEqual(post.body, "Student post")
        self.assertEqual(post.media_file.name, "posts/example.jpg")
        self.assertEqual(post.like_count_base, 3)
        self.assertEqual(post.comment_count_base, 2)
        self.assertEqual(post.liked_by.count(), 1)
        self.assertEqual(post.comments.get().text, "Keep comment")
        self.assertFalse(new.get_model("feed", "Post").objects.filter(pk="reset-club-post").exists())
        self.assertFalse(new.get_model("accounts", "Connection").objects.exists())
        self.assertEqual(new.get_model("accounts", "User").objects.get(pk=alice.pk).reply_minutes, 7)
        tables = connection.introspection.table_names()
        # The marketplace came back with new tables (market 0003); the retired rows stay gone.
        self.assertFalse(new.get_model("market", "Listing").objects.exists())
        self.assertFalse(new.get_model("market", "ListingPhoto").objects.exists())
        self.assertNotIn("market_rating", tables)
        # Events and clubs came back with new schemas (events 0003, clubs 0003); the retired tables
        # and their rows stay gone.
        self.assertFalse({"events_eventalert", "events_eventcomment"} & set(tables))
        self.assertFalse({"clubs_clubfile", "clubs_clubalert"} & set(tables))
        self.assertFalse(new.get_model("clubs", "Club").objects.exists())
