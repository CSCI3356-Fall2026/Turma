"""The majors/minors lists (core/constants.py), their hints, and the cleanup migration."""

import importlib

from django.apps import apps
from django.test import SimpleTestCase, TestCase

from accounts.forms import clean_year_major
from accounts.models import User
from clubs.services import MAJOR_INTERESTS
from core.constants import MAJORS, MINORS
from core.interests import THEME_OF


class ProgramListTests(SimpleTestCase):
    def test_lists_are_clean(self):
        for name, items in (("MAJORS", MAJORS), ("MINORS", MINORS)):
            self.assertEqual(len(items), len(set(items)), name)  # no duplicates
            self.assertEqual(items, sorted(items, key=str.lower), name)  # alphabetical for browsing
            self.assertTrue(all(x == x.strip() and 0 < len(x) <= 60 for x in items), name)  # fits User.major/minor max_length
        self.assertGreater(len(MAJORS), 50)
        self.assertGreater(len(MINORS), 60)

    def test_grouping_rules(self):
        # near-identical programs are one entry, and there is no B.A./B.S. split
        self.assertIn("Accounting", MAJORS)
        self.assertIn("Accounting", MINORS)
        for gone in ("Accounting for Finance and Consulting", "Accounting for CPAs", "Accounting for Finance & Consulting"):
            self.assertNotIn(gone, MAJORS + MINORS)
        self.assertFalse([x for x in MAJORS + MINORS if "B.S" in x or "B.A" in x])
        self.assertIn("Entrepreneurship", MAJORS)
        self.assertNotIn("Data Science", MAJORS)  # a minor only
        self.assertIn("Data Science", MINORS)
        self.assertIn("Undeclared", MAJORS)
        self.assertNotIn("Undeclared", MINORS)

    def test_hints_point_at_real_majors_and_interests(self):
        for major, interests in MAJOR_INTERESTS.items():
            self.assertIn(major, MAJORS)
            for i in interests:
                self.assertIn(i, THEME_OF, major)

    def test_form_validation(self):
        def check(**kw):
            class Post(dict):
                def getlist(self, k): return self.get(k, [])
            return clean_year_major(Post({"class_year": "2029", **kw}))
        self.assertEqual(check(major="Accounting", minor="Data Science")[1], {})
        self.assertIn("major", check(major="Data Science")[1])
        self.assertEqual(check(major="Accounting", minor="Nursing")[0]["minor"], "")  # unknown minor dropped
        self.assertIn("second_major", check(major="Accounting", second_major="Accounting")[1])


class CleanupMigrationTests(TestCase):
    def test_removed_programs_are_cleaned(self):
        mig = importlib.import_module("accounts.migrations.0005_update_majors_and_minors")
        make = lambda n, **kw: User.objects.create(username=f"{n}@bc.edu", email=f"{n}@bc.edu", name=n, initials="XX", **kw)
        a = make("a", major="Data Science", second_major="Data Science", minor="Nursing")
        b = make("b", major="Computer Science", second_major="Economics", minor="Economics")
        mig.forwards(apps, None)
        a.refresh_from_db(); b.refresh_from_db()
        self.assertEqual((a.major, a.second_major, a.minor), ("Undeclared", "", ""))
        self.assertEqual((b.major, b.second_major, b.minor), ("Computer Science", "Economics", "Economics"))
