"""The interest vocabulary (core/interests.py): shape, legacy upgrade, theme matching, and the data migration."""

import importlib

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import SimpleTestCase, TransactionTestCase

from core.constants import CATEGORY_INTERESTS, FILTER_INTERESTS
from core.interests import (
    INTEREST_THEMES, INTERESTS, LEGACY_INTERESTS, MAX_INTERESTS, MIN_INTERESTS, THEME_OF,
    theme_overlap, themed_chips, upgrade_interests,
)


class VocabularyTests(SimpleTestCase):
    def test_shape(self):
        self.assertEqual(len(INTERESTS), len(set(INTERESTS)))  # no duplicates across themes
        self.assertEqual(set(INTERESTS), set(THEME_OF))
        self.assertGreater(len(INTERESTS), 30)
        self.assertLess(MIN_INTERESTS, MAX_INTERESTS)
        for theme, group in INTEREST_THEMES.items():
            self.assertTrue(group, theme)

    def test_every_reference_is_in_the_vocabulary(self):
        for name in FILTER_INTERESTS + list(LEGACY_INTERESTS.values()):
            self.assertIn(name, THEME_OF)
        for category, names in CATEGORY_INTERESTS.items():
            for name in names:
                self.assertIn(name, THEME_OF, category)

    def test_upgrade_maps_dedupes_and_drops_unknowns(self):
        self.assertEqual(upgrade_interests(["Live music", "CS", "Data science", "Theatre"]), ["Music", "Coding", "AI", "Theater"])
        self.assertEqual(upgrade_interests(["Service", "Volunteering", "Ski", "Nonsense"]), ["Volunteering", "Outdoors"])
        self.assertEqual(upgrade_interests(["Running", "Running"]), ["Running"])
        self.assertEqual(upgrade_interests(None), [])

    def test_theme_overlap_only_counts_related_not_identical(self):
        self.assertEqual(theme_overlap(["Running"], ["Fitness"]), 1)            # same theme, different interest
        self.assertEqual(theme_overlap(["Running"], ["Running"]), 0)            # exact match is scored elsewhere
        self.assertEqual(theme_overlap(["Running", "Music"], ["Fitness", "Dance"]), 2)
        self.assertEqual(theme_overlap(["Running"], ["Music"]), 0)
        self.assertEqual(theme_overlap(["Running", "Fitness"], ["Fitness", "Sports"]), 0)  # theme already matched exactly
        self.assertEqual(theme_overlap(["Old name"], ["Running"]), 0)

    def test_themed_chips_marks_selected(self):
        groups = themed_chips(["Music"])
        self.assertEqual([g["theme"] for g in groups], list(INTEREST_THEMES))
        on = [c["name"] for g in groups for c in g["chips"] if c["on"]]
        self.assertEqual(on, ["Music"])


class MigrationTests(TransactionTestCase):
    def test_migration_upgrades_users_clubs_and_posts(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        targets = [("accounts", "0003_alter_user_privacy_bio_interests_and_more"),
                   ("clubs", "0001_initial"), ("feed", "0001_initial"),
                   ("events", "0001_initial"), ("market", "0001_initial"),
                   ("messaging", "0002_thread_created_by")]
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        executor.migrate(targets)
        historical = executor.loader.project_state(targets).apps
        User = historical.get_model("accounts", "User")
        Club = historical.get_model("clubs", "Club")
        Post = historical.get_model("feed", "Post")
        user = User.objects.create(username="legacy@bc.edu", email="legacy@bc.edu", name="Legacy L.",
                                   interests=["Live music", "CS", "Running", "Ski"])
        club = Club.objects.create(name="Music club", interests=["Live music", "Theatre"])
        post = Post.objects.create(author_user=user, body="Hello", interest_tags=["CS", "Data science"])
        mig = importlib.import_module("accounts.migrations.0004_upgrade_interest_vocabulary")
        for _ in range(2):  # Data migration remains safe to run twice.
            mig.forwards(historical, None)
            user.refresh_from_db(); club.refresh_from_db(); post.refresh_from_db()
            self.assertEqual(user.interests, ["Music", "Coding", "Running", "Outdoors"])
            self.assertEqual(club.interests, ["Music", "Theater"])
            self.assertEqual(post.interest_tags, ["Coding", "AI"])
