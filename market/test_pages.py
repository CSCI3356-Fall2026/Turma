"""Marketplace pages and actions through the test client, read as JSON (?format=json, or the
X-Requested-With: fetch header for actions). The rendered HTML is covered in test_frontend.py."""

from django.template import engines

from core.constants import SAFE_SPOTS
from django.test import override_settings

from . import services as svc
from .models import Listing
from .tests import MarketBase, fields, photo

AJAX = {"HTTP_X_REQUESTED_WITH": "fetch"}


class PageBase(MarketBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.jordan)

    def get(self, url, **query):
        """The page's data as JSON (?format=json); the HTML is covered in test_frontend.py."""
        r = self.client.get(url, {**query, "format": "json"})
        self.assertEqual(r.status_code, 200, r.content[:300])
        return r.json()


class BrowsePageTests(PageBase):
    def test_lists_with_filters_and_options(self):
        self.make(title="Road bike", category="Bikes", price="120")
        data = self.get("/market")
        self.assertEqual(data["template"], "market/browse.html")
        self.assertEqual([x["title"] for x in data["listings"]], ["Road bike", "Mini-fridge"])
        bike = data["listings"][0]
        self.assertEqual((bike["price"], bike["price_label"], bike["category"]), ("120.00", "$120", "Bikes"))
        self.assertEqual(bike["seller"]["name"], "Sarah K.")
        self.assertTrue(bike["cover_url"].startswith("/media/listings/"))
        self.assertEqual((data["has_more"], data["next_page"]), (False, None))
        self.assertEqual(data["categories"][0], "Textbooks")
        self.assertIn("price_low", data["sorts"])
        data = self.get("/market", q="bike", category="Bikes", max="200", sort="price_high")
        self.assertEqual([x["title"] for x in data["listings"]], ["Road bike"])
        self.assertEqual(data["filters"]["categories"], ["Bikes"])
        self.assertTrue(data["filters"]["active"])

    def test_sold_listings_leave_browse(self):
        svc.mark_sold(self.sarah, self.fridge)
        self.assertEqual(self.get("/market")["listings"], [])

    def test_signed_out_goes_to_welcome(self):
        self.client.logout()
        r = self.client.get("/market")
        self.assertRedirects(r, "/welcome?next=/market", fetch_redirect_response=False)


class DetailPageTests(PageBase):
    def test_buyer_view(self):
        data = self.get(f"/market/{self.fridge.pk}")
        self.assertEqual(data["template"], "market/detail.html")
        self.assertEqual(data["listing"]["title"], "Mini-fridge")
        self.assertEqual(data["listing"]["meetup_spot"], "O’Neill Library lobby")
        self.assertEqual(len(data["listing"]["photos"]), 1)
        self.assertFalse(data["is_seller"])
        self.assertEqual(data["relation"], "none")
        self.assertIsNone(data["sold_to"])

    def test_seller_view_shows_the_buyer(self):
        svc.mark_sold(self.sarah, self.fridge, self.riley)
        self.client.force_login(self.sarah)
        data = self.get(f"/market/{self.fridge.pk}")
        self.assertTrue(data["is_seller"])
        self.assertEqual(data["relation"], "self")
        self.assertEqual(data["sold_to"]["name"], "Riley T.")
        self.assertTrue(data["listing"]["is_sold"])
        self.client.force_login(self.jordan)  # others still see it's sold, not who bought it
        data = self.get(f"/market/{self.fridge.pk}")
        self.assertEqual((data["listing"]["status"], data["sold_to"]), ("sold", None))

    def test_unknown_or_blocked_is_404(self):
        self.assertEqual(self.client.get("/market/l_nope").status_code, 404)
        self.sarah.blocked.add(self.jordan)
        self.assertEqual(self.client.get(f"/market/{self.fridge.pk}").status_code, 404)

    def test_template_is_used_once_the_frontend_adds_it(self):
        loader = {"BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [], "OPTIONS": {
            "loaders": [("django.template.loaders.locmem.Loader", {"market/detail.html": "Detail: {{ listing.title }}"})],
        }}
        with override_settings(TEMPLATES=[loader]):
            engines._engines = {}
            try:
                r = self.client.get(f"/market/{self.fridge.pk}")
                self.assertEqual(r.content.decode(), "Detail: Mini-fridge")
                self.assertEqual(self.client.get(f"/market/{self.fridge.pk}?format=json")["Content-Type"], "application/json")
            finally:
                engines._engines = {}


class PostAndEditTests(PageBase):
    def post_new(self, files=None, **over):
        data = {**fields(**over), "photos": files if files is not None else [photo(), photo("b.jpg", content_type="image/jpeg")]}
        return self.client.post("/market/new", data, **AJAX)

    def test_form_says_what_cant_be_sold(self):
        data = self.get("/market/new", format="json")
        self.assertIn("Weapons and ammunition", data["not_allowed"])
        self.assertContains(self.client.get("/market/new"), "What can’t I sell?", count=2)  # mobile + desktop

    def test_item_checker_refuses_with_the_field(self):
        r = self.post_new(title="W E E D, 1/8")
        self.assertEqual(r.status_code, 400)
        body = r.json()
        self.assertEqual((body["ok"], body["field"]), (False, "title"))
        self.assertIn("Drugs, drug gear and prescription medicine aren’t allowed", body["error"])
        self.assertFalse(Listing.objects.filter(title__icontains="weed").exists())

    def test_form_options(self):
        data = self.get("/market/new")
        self.assertEqual(data["template"], "market/form.html")
        self.assertEqual(data["v"]["meetup_spot"], "O’Neill Library lobby")
        self.assertEqual(len(data["meetup_spots"]), len(SAFE_SPOTS))  # campus spots + dorm lobbies
        self.assertEqual(data["limits"]["photos"], 6)

    def test_post_a_listing(self):
        r = self.post_new(title="Calc textbook", category="Textbooks", price="25")
        self.assertEqual(r.status_code, 200)
        item = Listing.objects.get(title="Calc textbook")
        self.assertEqual(r.json()["redirect"], f"/market/{item.pk}")
        self.assertEqual((item.seller, item.photos.count()), (self.jordan, 2))

    def test_ajax_post_saves_the_toast_for_the_listing_page(self):
        # market.js posts the cover this way, then adds the other photos one request at a time.
        r = self.post_new(files=[photo()], title="Desk lamp")
        item = Listing.objects.get(title="Desk lamp")
        self.assertEqual((r.json()["listing"], r.json()["redirect"]), (item.pk, f"/market/{item.pk}"))
        self.assertIsNone(r.json()["toast"])
        self.assertEqual(self.client.post(f"/market/{item.pk}/photos", {"photo": photo("b.png")}, **AJAX).status_code, 200)
        self.assertEqual(item.photos.count(), 2)
        self.assertContains(self.client.get(f"/market/{item.pk}"), "Listing posted")

    def test_edit_page_reports_photos_that_failed(self):
        self.client.force_login(self.sarah)
        self.assertContains(self.client.get(f"/market/{self.fridge.pk}/edit?photos_failed=2"), "2 photos couldn’t upload.")
        self.assertNotContains(self.client.get(f"/market/{self.fridge.pk}/edit?photos_failed=x"), "couldn’t upload")

    def test_plain_form_redirects(self):
        r = self.client.post("/market/new", {**fields(title="Lamp"), "photos": [photo()]})
        self.assertRedirects(r, f"/market/{Listing.objects.get(title='Lamp').pk}", fetch_redirect_response=False)

    def test_errors_name_the_field(self):
        r = self.post_new(price="-3")
        self.assertEqual(r.status_code, 400)
        self.assertEqual((r.json()["ok"], r.json()["field"]), (False, "price"))
        r = self.post_new(files=[])
        self.assertEqual(r.json()["field"], "photos")
        r = self.client.post("/market/new", fields(meetup_spot="My room"))  # plain form keeps what was typed
        self.assertEqual(r.status_code, 400)
        self.assertEqual((r.context["error_field"], r.context["v"]["title"]), ("meetup_spot", "Mini-fridge"))
        self.assertContains(r, 'value="Mini-fridge"', status_code=400)

    def test_only_the_seller_can_open_or_save_edit(self):
        self.assertEqual(self.client.get(f"/market/{self.fridge.pk}/edit").status_code, 404)
        self.assertEqual(self.client.post(f"/market/{self.fridge.pk}/edit", fields(title="Mine")).status_code, 404)
        self.client.force_login(self.sarah)
        data = self.get(f"/market/{self.fridge.pk}/edit")
        self.assertEqual((data["v"]["title"], data["v"]["price"]), ("Mini-fridge", "40.00"))
        r = self.client.post(f"/market/{self.fridge.pk}/edit", fields(title="Mini-fridge (cold!)"), **AJAX)
        self.assertEqual(r.json()["toast"], "Listing saved")
        self.assertEqual(Listing.objects.get(pk=self.fridge.pk).title, "Mini-fridge (cold!)")


class SellerActionTests(PageBase):
    def act(self, path, data=None, who=None):
        if who:
            self.client.force_login(who)
        return self.client.post(f"/market/{self.fridge.pk}/{path}", data or {}, **AJAX)

    def test_actions_need_post(self):
        for path in ("delete", "sold", "relist", "photos", "photos/1/delete"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(f"/market/{self.fridge.pk}/{path}").status_code, 405)

    def test_non_sellers_are_refused(self):
        for path in ("delete", "sold", "relist"):
            with self.subTest(path=path):
                r = self.act(path)
                self.assertEqual(r.status_code, 400)
                self.assertIn("Only the seller", r.json()["error"])
        self.assertTrue(Listing.objects.filter(pk=self.fridge.pk, status="available").exists())

    def test_mark_sold_then_relist(self):
        r = self.act("sold", {"buyer": self.jordan.pk}, who=self.sarah)
        self.assertEqual((r.json()["toast"], r.json()["status_value"]), ("Marked as sold", "sold"))
        self.assertEqual(Listing.objects.get(pk=self.fridge.pk).sold_to, self.jordan)
        r = self.act("relist")
        self.assertEqual(r.json()["status_value"], "available")
        r = self.act("sold", {"buyer": ""})
        self.assertIsNone(Listing.objects.get(pk=self.fridge.pk).sold_to)
        self.act("relist")
        r = self.act("sold", {"buyer": "u_nobody"})
        self.assertIn("isn’t on Turma", r.json()["error"])

    def test_photos(self):
        r = self.act("photos", {"photo": photo()}, who=self.sarah)
        self.assertEqual(r.json()["photo"]["order"], 1)
        r = self.act("photos")
        self.assertEqual((r.status_code, r.json()["field"]), (400, "photos"))
        cover = self.fridge.photos.get(order=0)
        r = self.act(f"photos/{cover.pk}/delete")
        self.assertEqual(r.json()["toast"], "Photo removed")
        last = self.fridge.photos.get()
        r = self.act(f"photos/{last.pk}/delete")
        self.assertIn("at least one photo", r.json()["error"])
        self.client.force_login(self.jordan)
        self.assertIn("Only the seller", self.act("photos", {"photo": photo()}).json()["error"])

    def test_delete(self):
        r = self.act("delete", who=self.sarah)
        self.assertEqual(r.json()["redirect"], "/market/mine")
        self.assertFalse(Listing.objects.filter(pk=self.fridge.pk).exists())
        self.assertEqual(self.act("delete").status_code, 404)


class MinePageTests(PageBase):
    def test_my_listings_with_counts(self):
        self.client.force_login(self.sarah)
        lamp = self.make(title="Desk lamp")
        svc.mark_sold(self.sarah, lamp)
        data = self.get("/market/mine")
        self.assertEqual(data["template"], "market/mine.html")
        self.assertEqual([(x["title"], x["status"]) for x in data["listings"]],
                         [("Mini-fridge", "available"), ("Desk lamp", "sold")])
        self.assertEqual((data["active_count"], data["sold_count"]), (1, 1))
        self.client.force_login(self.jordan)
        self.assertEqual(self.get("/market/mine")["listings"], [])


class SavedPageTests(PageBase):
    def test_save_and_unsave_through_the_actions(self):
        url = f"/market/{self.fridge.pk}"
        self.assertFalse(self.get(url)["is_saved"])
        r = self.client.post(f"{url}/save", **AJAX)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["saved"])
        self.assertTrue(self.get(url)["is_saved"])
        self.assertEqual(self.get("/market")["saved_ids"], [self.fridge.pk])
        r = self.client.post(f"{url}/unsave", **AJAX)
        self.assertFalse(r.json()["saved"])
        self.assertFalse(self.get(url)["is_saved"])

    def test_seller_cannot_save_and_gets_is_saved_false(self):
        self.client.force_login(self.sarah)
        r = self.client.post(f"/market/{self.fridge.pk}/save", **AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertIn("your own listing", r.json()["error"])
        self.assertFalse(self.get(f"/market/{self.fridge.pk}")["is_saved"])

    def test_save_needs_post_and_a_visible_listing(self):
        self.assertEqual(self.client.get(f"/market/{self.fridge.pk}/save").status_code, 405)
        self.assertEqual(self.client.post("/market/l_nope/save", **AJAX).status_code, 404)
        from accounts.services import block

        block(self.sarah, self.jordan)
        self.assertEqual(self.client.post(f"/market/{self.fridge.pk}/save", **AJAX).status_code, 404)


class MessageSellerPageTests(PageBase):
    def connect(self):
        from accounts.services import accept_connection, request_connection
        accept_connection(self.sarah, request_connection(self.jordan, self.sarah))

    def test_needs_post(self):
        self.assertEqual(self.client.get(f"/market/{self.fridge.pk}/message").status_code, 405)

    def test_connected_goes_to_the_chat_with_the_listing_card(self):
        self.connect()
        r = self.client.post(f"/market/{self.fridge.pk}/message", {"text": "Still available?"}, **AJAX)
        data = r.json()
        self.assertEqual((data["outcome"], data["toast"]), ("sent", "Message sent"))
        self.assertTrue(data["redirect"].startswith("/messages/"))
        detail = self.get(f"/market/{self.fridge.pk}", format="json")
        self.assertTrue(detail["is_pursued"])
        html = self.client.get(data["redirect"]).content.decode()
        self.assertIn(f'href="/market/{self.fridge.pk}"', html)
        self.assertIn("Mini-fridge", html)
        self.assertIn("Still available?", html)
        self.client.force_login(self.sarah)  # the seller sees the card too
        self.assertContains(self.client.get(data["redirect"]), f'href="/market/{self.fridge.pk}"')

    def test_not_connected_sends_a_request(self):
        detail = self.get(f"/market/{self.fridge.pk}", format="json")
        self.assertEqual((detail["relation"], detail["is_pursued"]), ("none", False))
        data = self.client.post(f"/market/{self.fridge.pk}/message", {"text": "Hi!"}, **AJAX).json()
        self.assertEqual((data["outcome"], data["relation"]), ("requested", "sent"))
        self.assertEqual(data["redirect"], f"/market/{self.fridge.pk}")
        self.assertEqual(self.get(f"/market/{self.fridge.pk}", format="json")["relation"], "sent")
        r = self.client.post(f"/market/{self.fridge.pk}/message", {"text": "Hi?"}, **AJAX)
        self.assertEqual(r.status_code, 400)

    def test_seller_sees_listing_note_before_accepting(self):
        self.client.post(f"/market/{self.fridge.pk}/message", {"text": "Could I pick it up Friday?"}, **AJAX)
        self.assertNotContains(self.client.get("/connections"), "Could I pick it up Friday?")

        self.client.force_login(self.sarah)
        received = self.client.get("/connections")
        self.assertContains(received, "About “Mini-fridge”: Could I pick it up Friday?", count=2)
        self.assertContains(received, f'action="/people/{self.jordan.pk}/accept"')

    def test_connection_request_tracks_the_listing_through_acceptance_and_chat(self):
        listing_url = f"/market/{self.fridge.pk}"
        profile_url = "/profile?tab=listings"
        self.client.post(f"{listing_url}/message", {"text": "Is it still available?"}, **AJAX)

        profile = self.client.get(profile_url)
        self.assertEqual(profile.context["pursued_listings"], [self.fridge])
        self.assertContains(profile, "Contacted sellers")
        self.assertTrue(self.get(listing_url)["is_pursued"])
        self.assertEqual([item["id"] for item in self.get("/market/saved")["pursued"]], [self.fridge.pk])

        self.client.force_login(self.sarah)
        accepted = self.client.post(f"/people/{self.jordan.pk}/accept", **AJAX)
        self.assertEqual(accepted.json()["state"], "connected")
        self.assertNotContains(self.client.get(f"/u/{self.jordan.pk}?tab=listings"), "Contacted sellers")

        self.client.force_login(self.jordan)
        self.assertEqual(self.client.get(profile_url).context["pursued_listings"], [self.fridge])
        chat = self.client.post(f"{listing_url}/message", {"text": "Can we meet Friday?"}, **AJAX).json()
        self.assertEqual(chat["outcome"], "sent")
        self.assertContains(self.client.get(chat["redirect"]), f'href="{listing_url}"')
        self.assertEqual(self.client.get(profile_url).context["pursued_listings"], [self.fridge])

    def test_seller_can_mark_sold_to_a_buyer_who_only_sent_a_request(self):
        from accounts.services import block

        listing_url = f"/market/{self.fridge.pk}"
        self.client.post(f"{listing_url}/message", {"text": "I can pick it up today."}, **AJAX)
        self.client.force_login(self.riley)
        self.client.post(f"{listing_url}/message", {"text": "Still available?"}, **AJAX)
        block(self.sarah, self.riley)

        self.client.force_login(self.sarah)
        detail = self.client.get(listing_url)
        self.assertEqual([buyer.pk for buyer in detail.context["buyers"]], [self.jordan.pk])
        self.assertContains(detail, f'name="buyer" value="{self.jordan.pk}"')
        sold = self.client.post(f"{listing_url}/sold", {"buyer": self.jordan.pk}, **AJAX)
        self.assertEqual(sold.json()["status_value"], "sold")
        self.fridge.refresh_from_db()
        self.assertEqual(self.fridge.sold_to_id, self.jordan.pk)

    def test_plain_connection_request_returns_to_the_listing(self):
        listing_url = f"/market/{self.fridge.pk}"
        response = self.client.post(f"{listing_url}/message", {"text": "Hi!"})
        self.assertRedirects(response, listing_url)
        self.assertContains(self.client.get(listing_url), "Connection request sent")

    def test_plain_form_redirects_and_seller_is_refused(self):
        self.connect()
        r = self.client.post(f"/market/{self.fridge.pk}/message", {"text": "Hi"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith("/messages/"))
        self.client.force_login(self.sarah)
        r = self.client.post(f"/market/{self.fridge.pk}/message", {"text": "Hi"}, **AJAX)
        self.assertEqual((r.status_code, r.json()["error"]), (400, "That’s your listing."))

    def test_profile_lists_messaged_listings_only_for_me(self):
        self.connect()
        self.client.post(f"/market/{self.fridge.pk}/message", {"text": "Hi"}, **AJAX)
        r = self.client.get("/profile?tab=listings")
        self.assertEqual(list(r.context["pursued_listings"]), [self.fridge])
        self.assertContains(r, "Contacted sellers")
        self.client.force_login(self.sarah)
        r = self.client.get(f"/u/{self.jordan.pk}?tab=listings")
        self.assertNotIn("pursued_listings", r.context)
        self.assertNotContains(r, "Contacted sellers")
