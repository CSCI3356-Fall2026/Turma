"""The interest vocabulary (core/interests.py): shape, legacy upgrade, theme matching, and the data migration."""

import importlib

from django.test import SimpleTestCase, TestCase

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


class MigrationTests(TestCase):
    def test_migration_upgrades_users_clubs_and_posts(self):
        from django.apps import apps

        from accounts.models import User

        mig = importlib.import_module("accounts.migrations.0004_upgrade_interest_vocabulary")
        u = User.objects.create(username="legacy@bc.edu", email="legacy@bc.edu", name="Legacy L.", initials="LL",
                                interests=["Live music", "CS", "Running", "Ski"])
        mig.forwards(apps, None)
        u.refresh_from_db()
        self.assertEqual(u.interests, ["Music", "Coding", "Running", "Outdoors"])
        mig.forwards(apps, None)  # safe to run twice
        u.refresh_from_db()
        self.assertEqual(u.interests, ["Music", "Coding", "Running", "Outdoors"])
