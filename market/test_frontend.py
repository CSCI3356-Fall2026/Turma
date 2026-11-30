"""Marketplace frontend: the HTML pages render for each kind of viewer and wire up the backend's
URLs and fields. The data behind them is covered in test_pages.py and tests.py."""

from accounts.services import accept_connection, request_connection

from . import services as svc
from .tests import MarketBase, fields, photo


class FrontendBase(MarketBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.jordan)

    def html(self, url: str, status: int = 200) -> str:
        r = self.client.get(url)
        self.assertEqual(r.status_code, status)
        self.assertTrue(r["Content-Type"].startswith("text/html"))
        return r.content.decode()

    def connect(self, a, b):
        accept_connection(b, request_connection(a, b))


class NavTests(FrontendBase):
    def test_market_is_live_in_both_navs(self):
        page = self.html("/")
        self.assertIn('href="/market"', page)
        self.assertNotIn("nav-placeholder", page)

    def test_market_is_the_active_tab_on_market_pages(self):
        for url in ("/market", "/market/mine", "/market/saved", "/market/new", f"/market/{self.fridge.pk}"):
            with self.subTest(url=url):
                self.assertIn('class="side-link on" href="/market" aria-current="page"', self.html(url))


class BrowseTests(FrontendBase):
    def test_cards_show_price_tile_save_and_seller(self):
        page = self.html("/market")
        self.assertIn(f'id="d-mk-{self.fridge.pk}"', page)
        self.assertIn('class="mk-price-big" aria-hidden="true">$40<', page)
        self.assertIn(f'action="/market/{self.fridge.pk}/save"', page)
        self.assertIn("Sarah K.", page)
        self.assertIn("Today’s picks", page)

    def test_saved_listings_show_saved_and_post_to_unsave(self):
        svc.save_listing(self.jordan, self.fridge)
        page = self.html("/market")
        self.assertIn(f'action="/market/{self.fridge.pk}/unsave"', page)
        self.assertIn('aria-pressed="true"', page)

    def test_filters_keep_their_state_and_show_removable_chips(self):
        page = self.html("/market?q=fridge&category=Furniture&max=100")
        self.assertIn("Results for “fridge”", page)
        self.assertIn('value="Furniture" checked', page)
        self.assertIn('href="/market?q=fridge&amp;max=100"', page)  # ✕ on the Furniture chip
        self.assertIn("$0–$100", page)

    def test_no_results_offers_to_clear(self):
        page = self.html("/market?q=zzzz")
        self.assertIn("Nothing matches that yet", page)
        self.assertIn("Clear filters", page)

    def test_listing_without_photos_shows_category_art(self):
        self.fridge.photos.all().delete()
        self.assertIn("mk-banner art g2", self.html("/market"))


class DetailTests(FrontendBase):
    def test_connected_buyer_gets_the_message_box(self):
        self.connect(self.jordan, self.sarah)
        page = self.html(f"/market/{self.fridge.pk}")
        self.assertIn(f'action="/market/{self.fridge.pk}/message"', page)
        self.assertIn("Send Sarah a message", page)
        self.assertIn("Still available?", page)
        self.assertNotIn("Mark as sold", page)

    def test_stranger_sends_with_a_connection_request(self):
        page = self.html(f"/market/{self.fridge.pk}")
        self.assertIn("Connect to message Sarah", page)
        self.assertIn("Send with connection request", page)

    def test_pending_request_hides_the_box(self):
        request_connection(self.jordan, self.sarah)
        if svc.relation(self.jordan, self.sarah) != "sent":
            self.skipTest("demo students accept right away")
        page = self.html(f"/market/{self.fridge.pk}")
        self.assertIn("Connection request sent", page)
        self.assertNotIn(f'action="/market/{self.fridge.pk}/message"', page)

    def test_seller_gets_tools_and_buyer_choices(self):
        self.connect(self.jordan, self.sarah)
        svc.contact_seller(self.jordan, self.fridge, "Still have it?")
        self.client.force_login(self.sarah)
        page = self.html(f"/market/{self.fridge.pk}")
        for bit in ("This is your listing.", f'href="/market/{self.fridge.pk}/edit"', "Who bought it?",
                    f'name="buyer" value="{self.jordan.pk}"', "Someone not on Turma",
                    f'action="/market/{self.fridge.pk}/delete"', "Delete this listing?"):
            self.assertIn(bit, page)
        self.assertNotIn(f'action="/market/{self.fridge.pk}/message"', page)

    def test_sold_listing_offers_relist_to_the_seller_and_nothing_to_buyers(self):
        svc.mark_sold(self.sarah, self.fridge, None)
        page = self.html(f"/market/{self.fridge.pk}")
        self.assertIn("This one’s gone", page)
        self.assertNotIn(f'/market/{self.fridge.pk}/save"', page)
        self.client.force_login(self.sarah)
        page = self.html(f"/market/{self.fridge.pk}")
        self.assertIn(f'action="/market/{self.fridge.pk}/relist"', page)
        self.assertIn("someone not on Turma", page)

    def test_every_photo_is_in_the_gallery(self):
        svc.add_photo(self.sarah, self.fridge, photo())
        page = self.html(f"/market/{self.fridge.pk}")
        self.assertEqual(page.count("data-mk-slide="), 2 * 2)  # phone + desktop shells
        self.assertIn("1</span> / 2", page)


class FormTests(FrontendBase):
    def test_new_form_has_every_field_and_the_preview(self):
        page = self.html("/market/new")
        for name in ("photos", "title", "price", "price_suffix", "category", "description", "meetup_spot"):
            self.assertIn(f'name="{name}"', page)
        self.assertIn('value="O’Neill Library lobby" checked', page)
        self.assertIn("data-mk-preview", page)
        self.assertIn('<option value="Vanderslice Hall lobby">', page)  # dorm suggestions

    def test_plain_post_creates_and_lands_on_the_listing(self):
        r = self.client.post("/market/new", fields(title="Desk chair", photos=[photo()]))
        item = self.jordan.listings.get(title="Desk chair")
        self.assertRedirects(r, f"/market/{item.pk}", fetch_redirect_response=False)
        self.assertIn("Desk chair", self.html(f"/market/{item.pk}"))

    def test_errors_show_next_to_the_field_and_keep_what_was_typed(self):
        r = self.client.post("/market/new", fields(title="Desk chair", price="-5", photos=[photo()]))
        self.assertEqual(r.status_code, 400)
        page = r.content.decode()
        self.assertIn('class="state err" role="alert"', page)
        self.assertIn('name="price" inputmode="decimal" value="-5"', page)
        self.assertIn('value="Desk chair"', page)

    def test_dorm_lobby_typed_in_the_dorm_box_is_the_meetup_spot(self):
        r = self.client.post("/market/new", fields(title="Desk chair", meetup_spot="",
                                                    meetup_spot_dorm="  Vanderslice Hall lobby ", photos=[photo()]))
        item = self.jordan.listings.get(title="Desk chair")
        self.assertEqual((r.status_code, item.meetup_spot), (302, "Vanderslice Hall lobby"))
        page = self.html(f"/market/{item.pk}/edit")
        self.assertIn('value="Vanderslice Hall lobby" data-mk-dorm', page)  # the dorm option comes back picked

    def test_a_campus_spot_wins_over_the_dorm_box(self):
        self.client.post("/market/new", fields(title="Desk chair", meetup_spot="Walsh lobby",
                                               meetup_spot_dorm="Xavier Hall lobby", photos=[photo()]))
        self.assertEqual(self.jordan.listings.get(title="Desk chair").meetup_spot, "Walsh lobby")

    def test_a_dorm_that_is_not_on_the_list_is_still_refused(self):
        r = self.client.post("/market/new", fields(meetup_spot="", meetup_spot_dorm="My room", photos=[photo()]))
        self.assertEqual(r.status_code, 400)
        self.assertIn("Pick a campus meetup spot.", r.content.decode())

    def test_edit_form_manages_photos(self):
        self.client.force_login(self.sarah)
        page = self.html(f"/market/{self.fridge.pk}/edit")
        self.assertIn("Edit listing", page)
        self.assertIn(f'action="/market/{self.fridge.pk}/photos"', page)
        self.assertIn('value="Mini-fridge"', page)


class MineAndSavedTests(FrontendBase):
    def test_mine_splits_active_and_sold(self):
        lamp = svc.create_listing(self.jordan, fields(title="Desk lamp"), [photo()])
        svc.create_listing(self.jordan, fields(title="Bike lock"), [photo()])
        svc.mark_sold(self.jordan, lamp, None)
        page = self.html("/market/mine")
        self.assertIn("Active · 1", page)
        self.assertIn("Sold · 1", page)
        self.assertIn(f'href="/market/{lamp.pk}/edit"', page)

    def test_saved_page_lists_saved_and_messaged(self):
        self.assertIn("Nothing saved yet", self.html("/market/saved"))
        svc.save_listing(self.jordan, self.fridge)
        page = self.html("/market/saved")
        self.assertIn(f'id="d-mk-{self.fridge.pk}"', page)
        self.assertIn(f'action="/market/{self.fridge.pk}/unsave"', page)

    def test_saved_page_as_json(self):
        svc.save_listing(self.jordan, self.fridge)
        data = self.client.get("/market/saved?format=json").json()
        self.assertEqual([x["id"] for x in data["listings"]], [self.fridge.pk])
