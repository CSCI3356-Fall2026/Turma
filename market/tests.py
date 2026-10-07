"""Market pages and the mark-as-sold flow (spec §11.7, §8.10).

Run: .venv/bin/python manage.py test market
"""

import json

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase

from accounts.models import Notification, User
from core import clock
from market import services as svc
from market.models import Listing, Rating
from messaging.models import Message, Thread

AJAX = {"HTTP_X_REQUESTED_WITH": "fetch"}
GIF = (b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,"
       b"\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;")


class MarketBase(TestCase):
    def setUp(self) -> None:
        call_command("seed", stdout=open("/dev/null", "w"))
        self.jordan = User.objects.get(pk="u_jordan")
        self.client.force_login(self.jordan)

    def tearDown(self) -> None:
        clock.reset()

    def ajax_post(self, url: str, data: dict | None = None) -> dict:
        r = self.client.post(url, data or {}, **AJAX)
        out = json.loads(r.content)
        # Reloading successes carry their toast as a server message (shown after the reload).
        msgs = [m.message for m in r.wsgi_request._messages] if hasattr(r.wsgi_request, "_messages") else []
        if msgs and not out.get("toast"):
            out["toast"] = msgs[-1]
        return out

    def make_listing(self, seller: str = "u_kai", **kw) -> Listing:
        fields = dict(title="Skis", price=50, category="Other", description="Skis.", spot="Mods", area="Lower",
                      meetup_spot="Mods gate")
        fields.update(kw)
        return Listing.objects.create(seller=User.objects.get(pk=seller), **fields)


class BrowseTests(MarketBase):
    def test_browse_lists_available_listings_not_yours(self) -> None:
        r = self.client.get("/market")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn("Marketplace", html)
        self.assertIn("Today’s picks", html)
        for title in ["Mini-fridge", "Commuter bike + lock", "Game tickets", "Moving boxes", "Acoustic guitar"]:
            self.assertIn(title, html)
        ids = {x.pk for x in self.client.get("/market").context["m_rows"]}
        self.assertEqual(ids, {"l_fridge", "l_bike", "l_tickets", "l_boxes", "l_guitar", "l_lamp"})  # not own, not sold
        self.assertIn('href="/search?scope=market"', html)
        self.assertIn('data-theme="mkt"', html)
        self.assertIn("Lower · 1h ago", html)

    def test_saved_hearts_reflect_saves(self) -> None:
        html = self.client.get("/market").content.decode()
        self.assertIn('action="/market/l_fridge/save"', html)
        i = html.index('action="/market/l_fridge/save"')
        self.assertIn('class="save on"', html[i:i + 400])
        j = html.index('action="/market/l_bike/save"')
        self.assertNotIn('class="save on"', html[j:j + 400])

    def ids(self, url: str) -> set[str]:
        return {x.pk for x in self.client.get(url).context["m_rows"]}

    def test_filters(self) -> None:
        self.assertEqual(self.ids("/market?free=1"), {"l_boxes"})
        self.assertEqual(self.ids("/market?max=50"), {"l_fridge", "l_tickets", "l_boxes", "l_lamp"})
        self.assertEqual(self.ids("/market?min=50&max=100"), {"l_bike", "l_guitar"})
        r = self.client.get("/market?area=Newton")
        self.assertContains(r, "Today’s picks · near Newton")
        self.assertEqual({x.pk for x in r.context["m_rows"]}, {"l_bike"})
        self.assertEqual(self.ids("/market?cat=Tickets&cat=Bikes"), {"l_tickets", "l_bike"})
        self.assertEqual(self.ids("/market?area=Lower&cat=Furniture"), {"l_fridge", "l_lamp"})
        r = self.client.get("/market?area=Off-campus")
        self.assertContains(r, "No listings match. Try clearing a filter.")

    def test_quick_chips_toggle_and_keep_other_filters(self) -> None:
        r = self.client.get("/market?area=Lower&max=50")
        chips = r.context["chips"]
        self.assertEqual(chips["under50"], "/market?area=Lower")  # on → off
        self.assertEqual(chips["free"], "/market?area=Lower&max=50&free=1")
        self.assertEqual(chips["textbooks"], "/market?area=Lower&max=50&cat=Textbooks")
        self.assertTrue(r.context["f"].under_50)

    def test_paging_twelve_at_a_time(self) -> None:
        for i in range(15):
            self.make_listing(title=f"Thing {i}")
        r = self.client.get("/market")
        self.assertEqual(len(r.context["m_rows"]), 12)
        self.assertEqual(r.context["total"], 21)
        nxt = r.context["m_next"]
        self.assertTrue(nxt.startswith("/market/page?"))
        data = json.loads(self.client.get(nxt, **AJAX).content)
        self.assertTrue(data["ok"])
        self.assertEqual(data["html"].count('class="tile"'), 9)
        self.assertEqual(data["next"], "")
        spot = json.loads(self.client.get(r.context["d_next"], **AJAX).content)
        self.assertNotIn(" ago<", spot["html"])  # desktop tiles show the spot only

    def test_fail_mode_shows_error_state(self) -> None:
        html = self.client.get("/market?fail=1").content.decode()
        self.assertIn("Couldn’t load listings.", html)
        self.assertIn("Retry", html)
        r = self.client.get("/market/page?page=2", **AJAX)
        self.assertEqual(r.status_code, 503)
        self.client.get("/market?fail=0")

    def test_move_out_mode(self) -> None:
        data = self.ajax_post("/market/moveout", {"on": "1"})
        self.assertTrue(data["ok"])
        self.assertEqual(data["toast"], "Move-out mode on. We’ll alert you to free curb finds.")
        self.jordan.refresh_from_db()
        self.assertTrue(self.jordan.move_out_mode)
        r = self.client.get("/market")
        rows = r.context["m_rows"]
        self.assertEqual(rows[0].pk, "l_boxes")  # Free first
        self.assertEqual(rows[1].pk, "l_fridge")  # then badged
        self.assertIn('class="switch on"', r.content.decode())
        self.ajax_post("/market/moveout", {"on": "0"})
        self.jordan.refresh_from_db()
        self.assertFalse(self.jordan.move_out_mode)
        self.client.get("/market?moveout=1")
        self.jordan.refresh_from_db()
        self.assertTrue(self.jordan.move_out_mode)

    def test_move_out_alerts_on_new_free_listing(self) -> None:
        self.jordan.move_out_mode = True
        self.jordan.save()
        kai = User.objects.get(pk="u_kai")
        self.client.force_login(kai)
        self.client.post("/market/new", {
            "title": "Free couch", "price": "0", "category": "Furniture", "description": "Comfy.",
            "meetup_spot": "Mods gate", "photos": SimpleUploadedFile("c.gif", GIF, content_type="image/gif"),
        })
        self.assertTrue(Notification.objects.filter(user=self.jordan, text="Free curb find: Free couch").exists())

    def test_desktop_preview_prefers_recently_viewed(self) -> None:
        r = self.client.get("/market")
        self.assertEqual(r.context["preview"].pk, "l_fridge")  # newest saved
        self.client.get("/market/l_guitar")
        r = self.client.get("/market")
        self.assertEqual(r.context["preview"].pk, "l_guitar")
        self.assertEqual(r.context["preview_cta"], "connected")
        self.assertIn("No phone number shared.", r.content.decode())


class SaveTests(MarketBase):
    def test_toggle_save_and_saved_page(self) -> None:
        r = self.client.get("/market/saved")
        self.assertContains(r, "2 saved listings")
        self.assertContains(r, "Saved · 2")
        self.assertContains(r, "Removed from Saved")
        data = self.ajax_post("/market/l_fridge/save", {"_ok_off": "Removed from Saved"})
        self.assertEqual(data, {**data, "ok": True, "saved": False, "toast": "Removed from Saved"})
        r = self.client.get("/market/saved")
        self.assertContains(r, "1 saved listing")
        self.ajax_post("/market/l_tickets/save")
        r = self.client.get("/market/saved")
        self.assertContains(r, "No saves yet? Tap the heart on any listing to keep it here.")
        self.assertNotContains(r, "data-saved-empty hidden")

    def test_empty_card_hidden_when_saves_exist(self) -> None:
        html = self.client.get("/market/saved").content.decode()
        self.assertIn("data-saved-empty hidden", html)


class DetailTests(MarketBase):
    def test_connected_seller(self) -> None:
        r = self.client.get("/market/l_fridge")
        html = r.content.decode()
        self.assertEqual(r.context["cta"], "connected")
        self.assertIn("Message seller", html)
        self.assertIn("Listed 1 hour ago in Lower Campus", html)
        self.assertIn("1 / 3", html)
        self.assertIn('data-report="listing:l_fridge"', html)
        self.assertIn("data-safety", html)
        self.assertIn("/u/u_sarah?from=market", html)
        self.assertIn("https://www.google.com/maps/search/?api=1&amp;query=O%E2%80%99Neill%20Library%20lobby%2C%20Boston%20College", html)
        self.assertIn("a well-lit campus spot. Your number stays private in chat.", html)
        self.assertEqual(self.client.session[svc.RECENT_KEY][0], "l_fridge")

    def test_message_seller_opens_thread(self) -> None:
        data = self.ajax_post("/market/l_fridge/message")
        self.assertEqual(data["redirect"], "/messages/t_sarah")

    def test_not_connected_then_request_sent(self) -> None:
        item = self.make_listing()
        r = self.client.get(f"/market/{item.pk}")
        self.assertEqual(r.context["cta"], "none")
        self.assertContains(r, "Connect to message")
        self.assertContains(r, "Messaging opens once Kai accepts. Your question about the skis goes with the request.")
        data = self.ajax_post(f"/market/{item.pk}/connect")
        self.assertTrue(data["ok"])
        self.assertIn("once they accept", data["toast"])
        r = self.client.get(f"/market/{item.pk}")
        self.assertEqual(r.context["cta"], "pending")
        self.assertContains(r, "Request sent")

    def test_pending_own_and_sold_states(self) -> None:
        self.assertEqual(self.client.get("/market/l_boxes").context["cta"], "pending")
        r = self.client.get("/market/l_textbook")
        self.assertEqual(r.context["cta"], "own")
        self.assertContains(r, "Mark as sold")
        self.assertContains(r, "/market/l_textbook/edit")
        self.assertContains(r, 'id="m-sold-l_textbook"')
        self.assertContains(r, 'id="d-sold-l_textbook"')
        r = self.client.get("/market/l_lamp_sold")
        self.assertEqual(r.context["cta"], "sold")
        r = self.client.get("/market/l_speaker_sold")  # own + sold
        self.assertEqual(r.context["cta"], "sold")
        self.assertNotContains(r, "Who bought it?")

    def test_missing_listing_404(self) -> None:
        self.assertEqual(self.client.get("/market/l_nope").status_code, 404)


class CreateTests(MarketBase):
    def post_listing(self, **over):
        data = {"title": "Desk chair", "price": "$25", "category": "Furniture", "description": "Comfy chair.",
                "meetup_spot": "Walsh lobby", "photos": SimpleUploadedFile("a.gif", GIF, content_type="image/gif")}
        data.update(over)
        return self.client.post("/market/new", {k: v for k, v in data.items() if v is not None})

    def test_form_renders(self) -> None:
        r = self.client.get("/market/new")
        self.assertContains(r, "Add photos first")
        self.assertContains(r, "O’Neill Library lobby (safe spot)")
        self.assertContains(r, "Campus meetup spots are required for every listing.")
        self.assertContains(r, "Draft saved")
        self.assertContains(r, "turma:listing-draft")
        self.assertContains(r, 'class="tabbar"')

    def test_post_listing(self) -> None:
        r = self.post_listing()
        item = Listing.objects.get(title="Desk chair")
        self.assertRedirects(r, f"/market/{item.pk}", fetch_redirect_response=False)
        self.assertEqual(item.seller, self.jordan)
        self.assertEqual(item.price, 25)
        self.assertEqual((item.spot, item.area), ("Walsh", "Lower"))
        self.assertEqual(item.photos.count(), 1)
        msgs = [m.message for m in r.wsgi_request._messages]
        self.assertIn("Listing posted", msgs)

    def test_inline_errors(self) -> None:
        r = self.post_listing(title="", price="", description="", photos=None)
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        for msg in ["Add at least one photo.", "Add a title.", "Enter a price. Use 0 for Free.", "Add a description."]:
            self.assertIn(msg, html)
        self.assertIn('aria-invalid="true"', html)
        r = self.post_listing(meetup_spot="My dorm")
        self.assertContains(r, "Pick a campus meetup spot.")
        self.assertFalse(Listing.objects.filter(title="Desk chair").exists())

    def test_photo_limits(self) -> None:
        big = SimpleUploadedFile("big.gif", GIF + b"0" * (5 * 1024 * 1024), content_type="image/gif")
        r = self.post_listing(photos=big)
        self.assertContains(r, "Photos can be up to 5 MB each.")
        many = [SimpleUploadedFile(f"{i}.gif", GIF, content_type="image/gif") for i in range(7)]
        r = self.post_listing(photos=many)
        self.assertContains(r, "Add up to 6 photos.")

    def test_edit_listing_without_new_photos(self) -> None:
        r = self.client.get("/market/l_textbook/edit")
        self.assertContains(r, 'value="Data Science textbook"')
        r = self.client.post("/market/l_textbook/edit", {
            "title": "Data Science textbook (2nd ed.)", "price": "30", "category": "Textbooks",
            "description": "Like new.", "meetup_spot": "Walsh lobby",
        })
        self.assertRedirects(r, "/market/l_textbook", fetch_redirect_response=False)
        item = Listing.objects.get(pk="l_textbook")
        self.assertEqual(item.price, 30)
        self.assertEqual(item.title, "Data Science textbook (2nd ed.)")

    def test_cannot_edit_others_listing(self) -> None:
        self.assertEqual(self.client.get("/market/l_fridge/edit").status_code, 404)


class MineTests(MarketBase):
    def test_your_listings(self) -> None:
        r = self.client.get("/market/mine")
        html = r.content.decode()
        self.assertIn("2 active, 1 sold", html)
        self.assertIn("Your listings · 2 active, 1 sold", html)
        self.assertIn("Data Science textbook · $35", html)
        self.assertIn("1 inquiry", html)
        self.assertIn("0 inquiries", html)
        self.assertIn('data-open="m-sold-l_textbook"', html)
        self.assertIn('id="m-sold-l_notes"', html)
        self.assertNotIn('id="m-sold-l_speaker_sold"', html)


class MarkSoldTests(MarketBase):
    def test_component_lists_interested_buyers(self) -> None:
        html = self.client.get("/market/l_textbook").content.decode()
        self.assertIn("Who bought it?", html)
        self.assertIn('name="buyer" value="u_mike" checked', html)
        self.assertIn("Someone not on Turma", html)
        self.assertIn('id="m-rate-l_textbook"', html)
        self.assertIn('id="d-rate-l_textbook"', html)

    def test_sold_to_turma_buyer_then_rate(self) -> None:
        sales = self.jordan.sales
        data = self.ajax_post("/market/l_textbook/sold", {"buyer": "u_mike", "p": "d"})
        self.assertTrue(data["ok"])
        self.assertEqual(data["toast"], "Marked as sold")
        self.assertEqual(data["open"], "d-rate-l_textbook")
        html = data["replace"]["#d-rate-l_textbook"]
        self.assertIn("How was the sale with Mike T.?", html)
        self.assertIn('name="to" value="u_mike"', html)
        self.assertEqual(html.count("data-v="), 5)
        item = Listing.objects.get(pk="l_textbook")
        self.assertTrue(item.is_sold)
        self.assertEqual(item.sold_to_id, "u_mike")
        self.jordan.refresh_from_db()
        self.assertEqual(self.jordan.sales, sales + 1)
        self.assertTrue(Message.objects.filter(thread_id="t_mike", system="rating-request").exists())
        # Sold listings leave Browse (for Mike, who is connected and could see it).
        self.client.force_login(User.objects.get(pk="u_mike"))
        self.assertNotIn("l_textbook", {x.pk for x in self.client.get("/market").context["m_rows"]})
        self.client.force_login(self.jordan)

        data = self.ajax_post("/market/l_textbook/rate", {"to": "u_mike", "stars": "5"})
        self.assertEqual((data["ok"], data["toast"], data["reload"]), (True, "Thanks for rating", True))
        self.assertTrue(Rating.objects.filter(from_user=self.jordan, to_user_id="u_mike", stars=5).exists())

    def test_buyer_rates_seller_from_thread(self) -> None:
        self.ajax_post("/market/l_textbook/sold", {"buyer": "u_mike"})
        self.client.force_login(User.objects.get(pk="u_mike"))
        data = self.ajax_post("/market/l_textbook/rate", {"to": "u_jordan", "stars": "4"})
        self.assertTrue(data["ok"])
        self.assertTrue(Rating.objects.filter(from_user_id="u_mike", to_user=self.jordan, stars=4).exists())
        self.assertTrue(Message.objects.get(thread_id="t_mike", system="rating-request").rated)

    def test_sold_to_someone_not_on_turma_reloads(self) -> None:
        data = self.ajax_post("/market/l_notes/sold", {"buyer": ""})
        self.assertEqual((data["ok"], data["toast"], data.get("reload")), (True, "Marked as sold", True))
        self.assertNotIn("open", data)
        item = Listing.objects.get(pk="l_notes")
        self.assertTrue(item.is_sold)
        self.assertIsNone(item.sold_to)

    def test_sold_guards(self) -> None:
        data = self.ajax_post("/market/l_textbook/sold", {"buyer": "u_sarah"})  # never messaged
        self.assertFalse(data["ok"])
        data = self.ajax_post("/market/l_fridge/sold", {"buyer": ""})  # not the seller
        self.assertFalse(data["ok"])
        self.assertFalse(Listing.objects.get(pk="l_fridge").is_sold)

    def test_rating_guards(self) -> None:
        data = self.ajax_post("/market/l_textbook/rate", {"to": "u_mike", "stars": "5"})  # not sold yet
        self.assertFalse(data["ok"])
        self.ajax_post("/market/l_textbook/sold", {"buyer": "u_mike"})
        data = self.ajax_post("/market/l_textbook/rate", {"to": "u_mike", "stars": "9"})
        self.assertFalse(data["ok"])
        self.assertEqual(data["error"], "Pick 1 to 5 stars.")

    def test_non_ajax_sold_redirects_with_toast(self) -> None:
        r = self.client.post("/market/l_notes/sold", {"buyer": ""}, HTTP_REFERER="/market/mine")
        self.assertRedirects(r, "/market/mine", fetch_redirect_response=False)

    def test_thread_exists(self) -> None:
        self.assertTrue(Thread.objects.filter(pk="t_mike", listing_id="l_textbook").exists())
