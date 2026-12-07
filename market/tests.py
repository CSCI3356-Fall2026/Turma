"""Marketplace rules (market.services): validation, seller ownership, photos, sold status, saved
listings, Browse."""

import shutil
import tempfile
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings

from accounts.models import User
from accounts.services import ServiceError

from . import services as svc
from .models import Listing, ListingPhoto, SavedListing

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def student(key: str, name: str) -> User:
    return User.objects.create_user(
        username=f"{key}@bc.edu", email=f"{key}@bc.edu", name=name, initials=name[0],
        class_year="2028", major="Economics", onboarding_complete=True,
    )


def photo(name: str = "photo.png", data: bytes = PNG, content_type: str = "image/png") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, data, content_type=content_type)


def fields(**over) -> dict:
    base = {"title": "Mini-fridge", "description": "Works great, cold in 20 minutes.", "price": "40",
            "category": "Furniture", "meetup_spot": "O’Neill Library lobby"}
    return {**base, **over}


class MarketBase(TestCase):
    """Sarah sells, Jordan buys, Riley is someone else. Photos go to a throwaway folder."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._media = tempfile.mkdtemp()
        cls._media_override = override_settings(MEDIA_ROOT=cls._media)
        cls._media_override.enable()

    @classmethod
    def tearDownClass(cls):
        cls._media_override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.sarah = student("sarah", "Sarah K.")
        self.jordan = student("jordan", "Jordan D.")
        self.riley = student("riley", "Riley T.")
        self.fridge = svc.create_listing(self.sarah, fields(), [photo()])

    def make(self, seller=None, photos=1, **over) -> Listing:
        return svc.create_listing(seller or self.sarah, fields(**over), [photo() for _ in range(photos)])

    def refuses(self, fn, *args, contains: str = "", field: str = ""):
        with self.assertRaises(ServiceError) as e:
            fn(*args)
        if contains:
            self.assertIn(contains, str(e.exception))
        if field:
            self.assertEqual(e.exception.field, field)
        return e.exception


class CreateTests(MarketBase):
    def test_create_saves_listing_and_photos_together(self):
        item = self.make(photos=3, price="$35", price_suffix=" for  2 ")
        self.assertEqual(item.seller, self.sarah)
        self.assertEqual(item.price, Decimal("35.00"))
        self.assertEqual(item.price_suffix, "for 2")
        self.assertEqual(item.status, "available")
        self.assertEqual(list(item.photos.values_list("order", flat=True)), [0, 1, 2])
        self.assertTrue(item.photos.first().image.name.startswith(f"listings/{item.pk}-"))
        self.assertTrue(item.cover_url.startswith("/media/listings/"))

    def test_free_listing(self):
        item = self.make(price="0")
        self.assertTrue(item.is_free)

    def test_required_fields(self):
        for over, field in [({"title": "  "}, "title"), ({"description": ""}, "description"),
                            ({"price": ""}, "price"), ({"category": "Cars"}, "category"),
                            ({"meetup_spot": "My dorm"}, "meetup_spot")]:
            with self.subTest(field=field):
                self.refuses(svc.create_listing, self.sarah, fields(**over), [photo()], field=field)
        self.assertEqual(Listing.objects.count(), 1)

    def test_items_that_arent_allowed_are_refused_before_saving(self):
        """The item checker runs before anything is stored: no listing row and no photo file."""
        from django.conf import settings
        import os
        files_before = sum(len(f) for _, _, f in os.walk(settings.MEDIA_ROOT))
        e = self.refuses(svc.create_listing, self.sarah, fields(title="Glock 19"), [photo(), photo("b.png")],
                         field="title", contains="Weapons and ammunition aren’t allowed")
        self.assertIn("“glock”", str(e))
        self.refuses(svc.create_listing, self.sarah, fields(description="Comes with a free bong."), [photo()],
                     field="description")
        self.refuses(svc.create_listing, self.sarah, fields(price_suffix="or a case of beer"), [photo()],
                     field="price_suffix")
        self.assertEqual(Listing.objects.count(), 1)  # only the fridge from setUp
        self.assertEqual(sum(len(f) for _, _, f in os.walk(settings.MEDIA_ROOT)), files_before)
        self.make(title="Glue gun")  # harmless phrases still post

    def test_check_listings_reports_old_listings_without_changing_them(self):
        from io import StringIO
        from django.core.management import call_command
        # A listing saved before the checker existed (written straight to the table).
        Listing.objects.filter(pk=self.fridge.pk).update(description="Fridge, plus a bottle of vodka.")
        out = StringIO()
        call_command("check_listings", stdout=out)
        self.assertIn(f"{self.fridge.pk}  “Mini-fridge” by Sarah K.: Alcohol, tobacco and vapes "
                      "(found “vodka” in description)", out.getvalue())
        self.assertIn("1 listing breaks the item rules.", out.getvalue())
        self.assertTrue(Listing.objects.filter(pk=self.fridge.pk).exists())  # reported, not deleted
        Listing.objects.filter(pk=self.fridge.pk).update(description="Cold in 20 minutes.")
        out = StringIO()
        call_command("check_listings", stdout=out)
        self.assertIn("Every listing follows the item rules.", out.getvalue())

    def test_edits_are_checked_too(self):
        self.refuses(svc.update_listing, self.sarah, self.fridge, fields(title="Mini-fridge + vodka"), field="title")
        self.fridge.refresh_from_db()
        self.assertEqual(self.fridge.title, "Mini-fridge")

    def test_lengths(self):
        self.refuses(svc.create_listing, self.sarah, fields(title="x" * 61), [photo()], field="title")
        self.refuses(svc.create_listing, self.sarah, fields(description="x" * 1001), [photo()], field="description")
        self.refuses(svc.create_listing, self.sarah, fields(price_suffix="x" * 21), [photo()], field="price_suffix")

    def test_price_rules(self):
        self.assertEqual(svc.parse_price("4.50"), Decimal("4.50"))
        self.assertEqual(svc.parse_price("$1,200"), Decimal("1200.00"))
        for bad in ["-5", "abc", "NaN", "Infinity", "10000.01", "4.555"]:
            with self.subTest(price=bad):
                self.refuses(svc.parse_price, bad, field="price")

    def test_photos_are_required_and_limited(self):
        self.refuses(svc.create_listing, self.sarah, fields(), [], contains="at least one photo")
        self.refuses(svc.create_listing, self.sarah, fields(), [photo() for _ in range(7)], contains="up to 6")
        self.make(photos=6)

    def test_photo_type_and_size(self):
        bad = [photo("notes.pdf", content_type="application/pdf"), photo("x.svg", b"<svg/>", "image/svg+xml"),
               photo("page.html", b"<script>", "text/html"), photo("fake.png", content_type="text/plain"),
               photo("empty.png", b""), photo("big.jpg", b"x" * (4 * 1024 * 1024 + 1), "image/jpeg")]
        for f in bad:
            with self.subTest(file=f.name):
                self.refuses(svc.create_listing, self.sarah, fields(), [f], field="photos")
        self.assertEqual(Listing.objects.count(), 1)
        ok = svc.create_listing(self.sarah, fields(), [photo("a.WEBP", content_type="image/webp")])
        self.assertTrue(ok.photos.get().image.name.endswith(".webp"))


class OwnershipTests(MarketBase):
    def test_only_the_seller_edits(self):
        self.refuses(svc.update_listing, self.jordan, self.fridge, fields(title="Mine now"), contains="Only the seller")
        svc.update_listing(self.sarah, self.fridge, fields(title="Mini-fridge, barely used", price="35"))
        self.fridge.refresh_from_db()
        self.assertEqual(self.fridge.title, "Mini-fridge, barely used")
        self.assertEqual(self.fridge.price, Decimal("35.00"))

    def test_edit_is_validated(self):
        self.refuses(svc.update_listing, self.sarah, self.fridge, fields(price="-1"), field="price")

    def test_only_the_seller_deletes_and_files_go_too(self):
        self.refuses(svc.delete_listing, self.jordan, self.fridge)
        storage = self.fridge.photos.first().image.storage
        name = self.fridge.photos.first().image.name
        with self.captureOnCommitCallbacks(execute=True):
            svc.delete_listing(self.sarah, self.fridge)
        self.assertFalse(Listing.objects.filter(pk=self.fridge.pk).exists())
        self.assertFalse(ListingPhoto.objects.exists())
        self.assertFalse(storage.exists(name))

    def test_helpers(self):
        self.assertTrue(svc.is_seller(self.sarah, self.fridge))
        self.assertFalse(svc.is_seller(self.jordan, self.fridge))
        self.assertEqual(svc.mine(self.sarah), [self.fridge])
        self.assertEqual(svc.mine(self.jordan), [])


class DatabaseRuleTests(MarketBase):
    """The database refuses bad rows even if code skipped the services."""

    def bad(self, **values):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Listing.objects.filter(pk=self.fridge.pk).update(**values)

    def test_constraints(self):
        self.bad(price=Decimal("-1"))
        self.bad(category="Cars")
        self.bad(status="gone")
        self.bad(status="sold")  # sold without a sale time
        self.bad(sold_to=self.jordan)  # a buyer on an available listing
        from core.clock import now
        self.bad(status="sold", sold_at=now(), sold_to=self.sarah)  # sold to yourself


class PhotoTests(MarketBase):
    def test_seller_adds_up_to_six(self):
        self.refuses(svc.add_photo, self.jordan, self.fridge, photo(), contains="Only the seller")
        for _ in range(5):
            svc.add_photo(self.sarah, self.fridge, photo())
        self.assertEqual(list(self.fridge.photos.values_list("order", flat=True)), [0, 1, 2, 3, 4, 5])
        self.refuses(svc.add_photo, self.sarah, self.fridge, photo(), contains="up to 6")
        self.refuses(svc.add_photo, self.sarah, self.make(), photo("a.gif", content_type="image/svg+xml"), field="photos")

    def test_remove_keeps_order_and_at_least_one(self):
        cover = self.fridge.photos.get()
        self.refuses(svc.remove_photo, self.sarah, self.fridge, cover.pk, contains="at least one photo")
        second = svc.add_photo(self.sarah, self.fridge, photo())
        third = svc.add_photo(self.sarah, self.fridge, photo())
        self.refuses(svc.remove_photo, self.jordan, self.fridge, cover.pk, contains="Only the seller")
        with self.captureOnCommitCallbacks(execute=True):
            svc.remove_photo(self.sarah, self.fridge, cover.pk)
        self.assertEqual(list(self.fridge.photos.values_list("pk", "order")), [(second.pk, 0), (third.pk, 1)])
        self.assertFalse(cover.image.storage.exists(cover.image.name))
        self.refuses(svc.remove_photo, self.sarah, self.fridge, cover.pk, contains="isn’t there")
        self.refuses(svc.remove_photo, self.sarah, self.fridge, self.make().photos.get().pk, contains="isn’t there")


class SoldTests(MarketBase):
    def test_mark_sold_with_and_without_a_buyer(self):
        self.refuses(svc.mark_sold, self.jordan, self.fridge, self.jordan, contains="Only the seller")
        svc.mark_sold(self.sarah, self.fridge, self.jordan)
        self.fridge.refresh_from_db()
        self.assertEqual((self.fridge.status, self.fridge.sold_to), ("sold", self.jordan))
        self.assertIsNotNone(self.fridge.sold_at)
        self.refuses(svc.mark_sold, self.sarah, self.fridge, contains="already")
        other = self.make()
        svc.mark_sold(self.sarah, other)  # "Someone not on Turma"
        self.assertIsNone(Listing.objects.get(pk=other.pk).sold_to)

    def test_buyer_rules(self):
        self.refuses(svc.mark_sold, self.sarah, self.fridge, self.sarah, contains="your own listing")
        self.sarah.blocked.add(self.riley)
        self.refuses(svc.mark_sold, self.sarah, self.fridge, self.riley, contains="Someone not on Turma")

    def test_relist(self):
        self.refuses(svc.relist, self.sarah, self.fridge, contains="already available")
        svc.mark_sold(self.sarah, self.fridge, self.jordan)
        self.refuses(svc.relist, self.jordan, self.fridge, contains="Only the seller")
        svc.relist(self.sarah, self.fridge)
        self.fridge.refresh_from_db()
        self.assertEqual((self.fridge.status, self.fridge.sold_to, self.fridge.sold_at), ("available", None, None))

    def test_profiles_keep_sold_listings(self):
        lamp = self.make(title="Desk lamp")
        svc.mark_sold(self.sarah, lamp)
        self.assertEqual([(i.title, i.status) for i in svc.listings_by(self.sarah)],
                         [("Desk lamp", "sold"), ("Mini-fridge", "available")])
        self.assertEqual([i.title for i in svc.listings_by(self.sarah, include_sold=False)], ["Mini-fridge"])
        self.assertEqual(svc.mine(self.sarah)[0].title, "Mini-fridge")  # available first
        self.jordan.blocked.add(self.sarah)
        self.assertEqual(svc.listings_by(self.sarah, viewer=self.jordan), [])


class SavedTests(MarketBase):
    def test_save_is_idempotent_and_unsave_is_harmless(self):
        svc.save_listing(self.jordan, self.fridge)
        svc.save_listing(self.jordan, self.fridge)
        self.assertEqual(SavedListing.objects.count(), 1)
        self.assertTrue(svc.is_saved(self.jordan, self.fridge))
        self.assertFalse(svc.is_saved(self.riley, self.fridge))
        svc.unsave_listing(self.jordan, self.fridge)
        svc.unsave_listing(self.jordan, self.fridge)
        self.assertFalse(svc.is_saved(self.jordan, self.fridge))

    def test_refusals(self):
        self.refuses(svc.save_listing, self.sarah, self.fridge, contains="your own listing")
        svc.mark_sold(self.sarah, self.fridge)
        self.refuses(svc.save_listing, self.jordan, self.fridge, contains="already sold")
        from accounts.services import block

        bike = self.make(title="Road bike")
        block(self.jordan, self.sarah)
        self.refuses(svc.save_listing, self.jordan, bike, contains="isn’t available")

    def test_saved_by_is_newest_first_keeps_sold_and_hides_blocked(self):
        from accounts.services import block
        from core import clock
        from datetime import timedelta

        bike = self.make(title="Road bike")
        lamp = self.make(seller=self.riley, title="Desk lamp")
        svc.save_listing(self.jordan, self.fridge)
        clock.advance(timedelta(minutes=1))
        svc.save_listing(self.jordan, lamp)
        clock.advance(timedelta(minutes=1))
        svc.save_listing(self.jordan, bike)
        clock.reset()
        self.assertEqual(svc.saved_by(self.jordan), [bike, lamp, self.fridge])
        self.assertEqual(svc.saved_ids(self.jordan), {bike.pk, lamp.pk, self.fridge.pk})
        svc.mark_sold(self.sarah, bike)  # stays saved, now sold
        self.assertEqual([(x.title, x.status) for x in svc.saved_by(self.jordan)][0], ("Road bike", "sold"))
        block(self.riley, self.jordan)
        self.assertEqual(svc.saved_by(self.jordan), [bike, self.fridge])
        self.assertEqual(svc.saved_by(self.riley), [])  # saves are per student

    def test_deleting_the_listing_or_the_student_removes_saves(self):
        svc.save_listing(self.jordan, self.fridge)
        svc.save_listing(self.riley, self.fridge)
        self.riley.delete()
        self.assertEqual(SavedListing.objects.count(), 1)
        svc.delete_listing(self.sarah, self.fridge)
        self.assertEqual(SavedListing.objects.count(), 0)


class BrowseTests(MarketBase):
    def setUp(self):
        super().setUp()
        self.bike = self.make(title="Road bike", category="Bikes", price="120", description="Fits 5'8 to 6'.")
        self.book = self.make(title="Data Science textbook", category="Textbooks", price="35",
                              description="Barely highlighted.")
        self.boxes = self.make(title="Moving boxes", category="Other", price="0", description="Free, about 12.")
        self.mine = self.make(seller=self.jordan, title="Desk lamp", category="Furniture", price="10")

    def titles(self, **query) -> list[str]:
        from django.http import QueryDict
        q = QueryDict(mutable=True)
        for k, v in query.items():
            q.setlist(k, v if isinstance(v, list) else [v])
        rows, _ = svc.browse(self.jordan, svc.Filters.from_query(q))
        return [r.title for r in rows]

    def test_default_is_everything_available_but_mine_newest_first(self):
        self.assertEqual(self.titles(), ["Moving boxes", "Data Science textbook", "Road bike", "Mini-fridge"])

    def test_sold_and_blocked_are_hidden(self):
        svc.mark_sold(self.sarah, self.bike)
        self.assertNotIn("Road bike", self.titles())
        self.sarah.blocked.add(self.jordan)  # a block either way hides everything
        self.assertEqual(self.titles(), [])

    def test_search(self):
        self.assertEqual(self.titles(q="TEXTBOOK"), ["Data Science textbook"])
        self.assertEqual(self.titles(q="mini fridge"), ["Mini-fridge"])
        self.assertEqual(self.titles(q="highlighted"), ["Data Science textbook"])
        self.assertEqual(self.titles(q="zzz"), [])

    def test_filters(self):
        self.assertEqual(self.titles(category=["Bikes", "Textbooks", "Nope"]), ["Data Science textbook", "Road bike"])
        self.assertEqual(self.titles(free="1"), ["Moving boxes"])
        self.assertEqual(self.titles(min="30", max="50"), ["Data Science textbook", "Mini-fridge"])
        self.assertEqual(self.titles(min="100"), ["Road bike"])  # $500 on the slider means "and up"
        self.assertEqual(self.titles(min="50", max="30"), ["Data Science textbook", "Mini-fridge"])  # swapped
        self.assertEqual(len(self.titles(min="x", max="-4", sort="cheapest", page="0")), 1)  # max clamps to 0

    def test_sorting(self):
        self.assertEqual(self.titles(sort="price_low"), ["Moving boxes", "Data Science textbook", "Mini-fridge", "Road bike"])
        self.assertEqual(self.titles(sort="price_high"), ["Road bike", "Mini-fridge", "Data Science textbook", "Moving boxes"])

    def test_pages_and_query_count(self):
        for i in range(svc.PER_PAGE):
            self.make(title=f"Poster {i}", photos=2)
        with self.assertNumQueries(4):  # blocks (2), listings with sellers (1), all their photos (1)
            first, more = svc.browse(self.jordan)
            [item.cover_url for item in first]
        self.assertEqual((len(first), more), (svc.PER_PAGE, True))
        second, more = svc.browse(self.jordan, svc.Filters(page=2))
        self.assertEqual((len(second), more), (4, False))


class DemoDataTests(TestCase):
    def test_demo_photos_are_valid_pngs(self):
        from .demo import demo_png
        data = demo_png("Bikes", size=8)
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(data[12:16], b"IHDR")
        self.assertNotEqual(demo_png("Bikes", size=8, shade=1), data)

    def test_seed_has_listings_for_every_role(self):
        from django.conf import settings
        from django.core.management import call_command
        from io import StringIO
        call_command("seed", stdout=StringIO())
        self.assertEqual(Listing.objects.count(), 10)
        self.assertEqual(set(Listing.objects.values_list("category", flat=True)),
                         {"Textbooks", "Furniture", "Bikes", "Tickets", "Electronics", "Other"})
        speaker = Listing.objects.get(pk="l_speaker_sold")
        self.assertEqual((speaker.seller_id, speaker.status, speaker.sold_to), ("u_jordan", "sold", None))
        self.assertEqual(Listing.objects.get(pk="l_lamp_sold").sold_to_id, "u_jordan")
        self.assertEqual(Listing.objects.get(pk="l_fridge").photos.count(), 3)
        self.assertIn("turma-test-media-", str(settings.MEDIA_ROOT))  # never the real media/ folder
        jordan = User.objects.get(pk="u_jordan")
        self.assertEqual([i.pk for i in svc.mine(jordan)], ["l_textbook", "l_notes", "l_speaker_sold"])
        rows, _ = svc.browse(jordan)
        self.assertEqual(len(rows), 6)  # 10 minus Jordan's 3 minus Sarah's sold lamp


class ContactSellerTests(MarketBase):
    """Message seller / Connect to message, and the listings I've messaged about."""

    def connect(self, a, b):
        from accounts.services import accept_connection, request_connection
        accept_connection(b, request_connection(a, b))

    def test_connected_messages_go_into_the_one_dm_tagged_with_the_listing(self):
        from messaging.services import existing_dm
        self.connect(self.jordan, self.sarah)
        t, outcome = svc.contact_seller(self.jordan, self.fridge, "  Still available?  ")
        self.assertEqual(outcome, "sent")
        self.assertEqual(t, existing_dm(self.jordan, self.sarah))
        msg = t.messages.get()
        self.assertEqual((msg.text, msg.listing, msg.sender), ("Still available?", self.fridge, self.jordan))
        lamp = self.make(title="Lamp")
        t2, _ = svc.contact_seller(self.jordan, lamp, "And the lamp?")
        self.assertEqual(t2, t)  # still one chat per pair

    def test_not_connected_sends_a_request_with_the_message_as_note(self):
        from accounts.models import Connection
        t, outcome = svc.contact_seller(self.jordan, self.fridge, "Is it cold?")
        self.assertEqual((t, outcome), (None, "requested"))
        c = Connection.objects.get(from_user=self.jordan, to_user=self.sarah)
        self.assertEqual((c.status, c.note), (Connection.PENDING, "About “Mini-fridge”: Is it cold?"))
        self.assertTrue(svc.is_pursued(self.jordan, self.fridge))
        self.refuses(svc.contact_seller, self.jordan, self.fridge, "Again?", contains="still pending")

    def test_seller_already_asked_me_so_sending_accepts_and_messages(self):
        from accounts.services import are_connected, request_connection
        request_connection(self.sarah, self.jordan)
        t, outcome = svc.contact_seller(self.jordan, self.fridge, "Yes, I’ll take it")
        self.assertEqual(outcome, "sent")
        self.assertTrue(are_connected(self.jordan, self.sarah))
        self.assertEqual(t.messages.get().listing, self.fridge)

    def test_refusals(self):
        from accounts.services import block
        self.refuses(svc.contact_seller, self.sarah, self.fridge, "hi", contains="your listing")
        self.refuses(svc.contact_seller, self.jordan, self.fridge, "   ", contains="Write a message")
        svc.mark_sold(self.sarah, self.fridge)
        self.refuses(svc.contact_seller, self.jordan, self.fridge, "hi", contains="already sold")
        lamp = self.make(title="Lamp")
        block(self.sarah, self.riley)
        self.refuses(svc.contact_seller, self.riley, lamp, "hi", contains="isn’t available")

    def test_pursued_by_newest_first_each_once_sold_stays_blocks_hidden(self):
        from accounts.services import block
        self.connect(self.jordan, self.sarah)
        bike = self.make(seller=self.riley, title="Bike")
        svc.contact_seller(self.jordan, self.fridge, "fridge?")
        svc.contact_seller(self.jordan, bike, "bike?")
        self.assertEqual(svc.pursued_by(self.jordan), [bike, self.fridge])
        svc.contact_seller(self.jordan, self.fridge, "fridge again")
        self.assertEqual(svc.pursued_by(self.jordan), [self.fridge, bike])
        self.assertEqual(svc.pursued_by(self.sarah), [])  # the seller's replies don't count
        svc.mark_sold(self.sarah, self.fridge)
        self.assertEqual([x.status for x in svc.pursued_by(self.jordan)], ["sold", "available"])
        block(self.riley, self.jordan)
        self.assertEqual(svc.pursued_by(self.jordan), [self.fridge])

    def test_deleting_the_listing_keeps_the_request_for_rate_limiting(self):
        from accounts.models import ConnectionRequestLog

        svc.contact_seller(self.jordan, self.fridge, "hi")
        svc.delete_listing(self.sarah, self.fridge)

        self.assertEqual(svc.pursued_by(self.jordan), [])
        self.assertIsNone(ConnectionRequestLog.objects.get(user=self.jordan).listing_id)

    def test_deleting_the_listing_keeps_the_message(self):
        self.connect(self.jordan, self.sarah)
        t, _ = svc.contact_seller(self.jordan, self.fridge, "hi")
        svc.delete_listing(self.sarah, self.fridge)
        self.assertIsNone(t.messages.get().listing)
        self.assertEqual(svc.pursued_by(self.jordan), [])
