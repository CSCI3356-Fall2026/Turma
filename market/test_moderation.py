"""The marketplace item checker (market.moderation): what it blocks, what it lets through, and how it
handles simple tricks. These don't touch the database."""

from django.test import SimpleTestCase

from core.management.commands.seed import LISTINGS

from .moderation import RULES, check, not_allowed


def reason(title: str = "", description: str = "", price_suffix: str = "") -> str | None:
    p = check({"title": title, "description": description, "price_suffix": price_suffix})
    return p.reason if p else None


class BlocksTests(SimpleTestCase):
    def test_each_kind_of_item_is_blocked(self):
        cases = {
            "Glock 19": "Weapons and ammunition",
            "Box of ammo": "Weapons and ammunition",
            "Weed, 1/8": "Drugs, drug gear and prescription medicine",
            "Extra Adderall": "Drugs, drug gear and prescription medicine",
            "Glass bong": "Drugs, drug gear and prescription medicine",
            "Vodka handle": "Alcohol, tobacco and vapes",
            "JUUL pods": "Alcohol, tobacco and vapes",
            "Fake ID (NJ)": "Fake IDs and counterfeit goods",
            "Counterfeit sneakers": "Fake IDs and counterfeit goods",
            "CSCI 1101 exam answers": "Exam answers and paid schoolwork",
            "I'll write your essay": "Exam answers and paid schoolwork",
            "Sex toy, unopened": "Adult content and services",
            "Stolen bike, cheap": "Stolen items",
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                self.assertEqual(reason(title), expected)

    def test_plurals_and_capitals(self):
        self.assertEqual(reason("GUNS"), "Weapons and ammunition")
        self.assertEqual(reason("Fake-IDs for sale"), "Fake IDs and counterfeit goods")
        self.assertEqual(reason("Cigarettes"), "Alcohol, tobacco and vapes")

    def test_simple_tricks_are_caught(self):
        for title in ("w33d", "W E E D", "w.e.e.d", "w-e-e-d", "$hrooms", "t3st b4nk", "WÉED", "AR15", "ar-15 parts"):
            with self.subTest(title=title):
                self.assertIsNotNone(reason(title))

    def test_description_and_price_note_are_checked_too(self):
        p = check({"title": "Mini-fridge", "description": "Comes with a free bong."})
        self.assertEqual((p.field, p.word), ("description", "bong"))
        p = check({"title": "Mini-fridge", "description": "Cold.", "price_suffix": "or a 30 rack of beer"})
        self.assertEqual(p.field, "price_suffix")

    def test_message_names_the_reason_and_word(self):
        p = check({"title": "Vintage pistol"})
        self.assertEqual(p.message, "Weapons and ammunition aren’t allowed on the Turma Marketplace "
                                    "(found “pistol”). Edit your listing to remove it.")


class AllowsTests(SimpleTestCase):
    def test_normal_dorm_items_pass(self):
        for title in ("Mini-fridge", "Glue gun", "Nerf guns x2", "Hot glue gun + sticks", "Massage gun",
                      "Wine glasses set of 4", "Wine rack", "Shot glasses", "Weed whacker", "Root beer float maker",
                      "Rifle Paper Co planner", "Gunmetal laptop sleeve", "Begun knitting kit", "Molly's old desk",
                      "Method chemistry book", "Gin rummy cards", "Bullet journal", "Coffee grinder",
                      "Rubbing alcohol, unopened", "Econ 1131 notes", "1080p monitor", "Thesis binding"):
            with self.subTest(title=title):
                self.assertIsNone(reason(title))

    def test_every_demo_listing_passes(self):
        for lid, title, _price, suffix, *_rest in LISTINGS:
            description = _rest[-2]
            with self.subTest(listing=lid):
                self.assertIsNone(reason(title, description, suffix))

    def test_not_allowed_lists_every_rule(self):
        self.assertEqual(not_allowed(), [r.reason for r in RULES])
        self.assertEqual(len(not_allowed()), 8)
