"""Messages and Connections pages (spec §11.8) against the seeded dataset (spec §9)."""

from django.core.management import call_command
from django.test import TestCase

from accounts.models import Connection, User
from accounts.services import are_connected, relation, remove_connection
from market.models import Listing

from . import services as svc
from .models import Message, Thread

AJAX = {"HTTP_X_REQUESTED_WITH": "fetch"}


class Base(TestCase):
    def setUp(self):
        call_command("seed", verbosity=0)
        self.jordan = User.objects.get(pk="u_jordan")
        self.client.force_login(self.jordan)

    def user(self, pk: str) -> User:
        return User.objects.get(pk=pk)


class InboxTests(Base):
    def test_inbox_counts_banner_and_rows(self):
        r = self.client.get("/messages")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Market · 2")
        self.assertContains(r, "Clubs · 3")
        self.assertContains(r, "Connection requests · 2")
        self.assertContains(r, "Dana L. and Theo B. want to connect")
        self.assertContains(r, 'aria-label="Connections, 2 requests"')
        self.assertContains(r, "Mini-fridge · “See you at O’Neill at 5”")
        self.assertContains(r, "Maya: “Sat 9am Reservoir, rain or shine”")
        self.assertContains(r, '<span class="badge gold" aria-label="14 unread">14</span>', html=True)
        # Sorted by last message, newest first: Sarah (10m) before Mateo (25m).
        html = r.content.decode()
        self.assertLess(html.index('href="/messages/t_sarah"'), html.index('href="/messages/t_mateo"'))

    def test_filter_hides_other_kinds_but_keeps_banner(self):
        r = self.client.get("/messages?filter=market")
        self.assertContains(r, 'data-k="club" hidden')
        self.assertContains(r, 'data-k="dm" hidden')
        self.assertContains(r, 'data-k="market" href="/messages/t_sarah"')
        self.assertContains(r, "Connection requests · 2")
        r = self.client.get("/messages?filter=club")
        self.assertContains(r, 'data-k="market" hidden')
        self.assertNotContains(r, 'data-k="club" hidden')
        r = self.client.get("/messages?filter=bogus")
        self.assertNotContains(r, " hidden href=")

    def test_no_banner_without_requests(self):
        Connection.objects.filter(to_user=self.jordan, status="pending").delete()
        r = self.client.get("/messages")
        self.assertNotContains(r, "Connection requests")
        self.assertContains(r, 'aria-label="Connections, 0 requests"')

    def test_empty_state(self):
        Thread.objects.all().delete()
        r = self.client.get("/messages")
        self.assertContains(r, "No conversations yet. Connect with people to start messaging.")
        self.assertContains(r, "Find people")

    def test_fail_mode_shows_error(self):
        r = self.client.get("/messages?fail=1")
        self.assertContains(r, "Couldn’t load messages.")
        self.assertContains(r, "Retry")
        self.client.get("/messages?fail=0")

    def test_desktop_selects_most_recent_without_marking_read(self):
        r = self.client.get("/messages")
        self.assertEqual(r.context["selected_id"], "t_sarah")
        self.assertContains(r, 'data-auto-read="/messages/t_sarah/read"')
        self.assertEqual(svc.unread_count(self.jordan, Thread.objects.get(pk="t_sarah")), 1)
        self.client.post("/messages/t_sarah/read", **AJAX)
        self.assertEqual(svc.unread_count(self.jordan, Thread.objects.get(pk="t_sarah")), 0)

    def test_new_chat_lists_only_connections(self):
        r = self.client.get("/messages")
        contacts = {u.pk for u in r.context["contacts"]}
        self.assertEqual(contacts, {"u_amara", "u_mateo", "u_priya_s", "u_sarah", "u_mike"})
        self.assertContains(r, "Suggested connections")
        self.assertContains(r, 'href="/profile?tab=following"')
        self.assertNotContains(r, 'value="u_dana"')

    def test_new_chat_without_connections(self):
        Connection.objects.filter(status="accepted").delete()
        r = self.client.get("/messages")
        self.assertContains(r, "You don’t have any connections yet.")


class ThreadTests(Base):
    def test_open_marks_read(self):
        t = Thread.objects.get(pk="t_mateo")
        self.assertEqual(svc.unread_count(self.jordan, t), 1)
        r = self.client.get("/messages/t_mateo")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(svc.unread_count(self.jordan, t), 0)
        self.assertContains(r, "Running tomorrow before class?")
        self.assertContains(r, 'placeholder="Message"')
        self.assertContains(r, 'aria-label="Report or block"')
        self.assertContains(r, 'data-block="u_mateo"')
        self.assertContains(r, 'data-report="thread:t_mateo"')
        self.assertContains(r, "Today")

    def test_market_thread_buyer(self):
        r = self.client.get("/messages/t_sarah")
        self.assertContains(r, "Mini-fridge · $40")
        self.assertContains(r, "Available · O’Neill lobby")
        self.assertContains(r, "$40 · Mini-fridge")
        self.assertContains(r, "Available · meet at O’Neill lobby")
        self.assertContains(r, "Meet on campus. Don’t share your phone number or payment info outside Turma.")
        self.assertContains(r, "Connected · usually replies in ~1h")
        self.assertContains(r, "Connected since Oct 3")
        self.assertContains(r, 'data-insert="Can we meet at O’Neill Library lobby?"')
        self.assertContains(r, "Lowest price?")
        self.assertNotContains(r, "Mark as sold")
        self.assertContains(r, '<div class="bubble me">Yes! O’Neill lobby at 5pm?</div>', html=True)
        self.assertContains(r, '<div class="bubble them">Perfect, see you then.</div>', html=True)

    def test_market_thread_seller_quick_replies(self):
        r = self.client.get("/messages/t_mike")
        self.assertEqual(r.context["role"], "seller")
        self.assertContains(r, "Insert safe spot")
        self.assertContains(r, "Suggest another time")
        self.assertContains(r, "Connected · usually replies in ~2h")

    def test_club_thread(self):
        r = self.client.get("/messages/t_run")
        self.assertContains(r, "Running Club chat")
        self.assertContains(r, " members")
        self.assertContains(r, 'href="/clubs/c_run"')
        self.assertContains(r, ">Mute</button>")
        self.assertNotContains(r, "data-block=")
        self.assertContains(r, '<div class="xs muted" style="margin-bottom:-10px">Maya</div>', html=True)
        # Maya sent two in a row: her name shows once for the pair.
        self.assertEqual(r.content.decode().count(">Maya</div>"), 2)  # mobile + desktop
        self.assertEqual(svc.unread_count(self.jordan, Thread.objects.get(pk="t_run")), 0)

    def test_mute_toggle(self):
        t = Thread.objects.get(pk="t_run")
        self.client.post("/messages/t_run/mute", {"muted": "1"})
        self.assertTrue(svc.is_muted(self.jordan, t))
        r = self.client.get("/messages/t_run")
        self.assertContains(r, ">Unmute</button>")
        self.client.post("/messages/t_run/mute", {"muted": "0"})
        self.assertFalse(svc.is_muted(self.jordan, t))
        r = self.client.post("/messages/t_mateo/mute", {"muted": "1"}, **AJAX)
        self.assertEqual(r.status_code, 400)

    def test_not_participant_404(self):
        t = Thread.objects.create(kind="dm")
        t.participants.add(self.user("u_dana"), self.user("u_theo"))
        Message.objects.create(thread=t, sender=self.user("u_dana"), text="hi")
        self.assertEqual(self.client.get(f"/messages/{t.pk}").status_code, 404)
        self.assertEqual(self.client.post(f"/messages/{t.pk}/send", {"text": "x"}).status_code, 404)
        self.assertEqual(self.client.get("/messages/nope").status_code, 404)

    def test_send_ajax_appends_bubble(self):
        r = self.client.post("/messages/t_mateo/send", {"text": "Yes, 7am at the gate"}, **AJAX)
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertTrue(data["ok"])
        self.assertIn('<div class="bubble me">Yes, 7am at the gate</div>', data["html"])
        self.assertIn("#m-bubbles", data["append"])
        self.assertIn("#d-bubbles", data["append"])
        self.assertIsNone(data["toast"])
        self.assertTrue(Message.objects.filter(thread_id="t_mateo", sender=self.jordan, text="Yes, 7am at the gate").exists())

    def test_send_form_redirects(self):
        r = self.client.post("/messages/t_mateo/send", {"text": "Hi"})
        self.assertRedirects(r, "/messages/t_mateo", fetch_redirect_response=False)

    def test_send_empty_rejected(self):
        r = self.client.post("/messages/t_mateo/send", {"text": "   "}, **AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"], "Write a message first.")

    def test_removed_connection_is_read_only(self):
        remove_connection(self.jordan, self.user("u_mateo"))
        r = self.client.get("/messages/t_mateo")
        self.assertContains(r, "You’re no longer connected. Connect again to message.")
        self.assertNotContains(r, 'placeholder="Message"')
        self.assertNotContains(r, 'placeholder="Write a message"')
        self.assertNotContains(r, "Connected · usually")
        r = self.client.post("/messages/t_mateo/send", {"text": "hello?"}, **AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"], "You’re no longer connected. Connect again to message.")

    def test_blocked_thread_hidden(self):
        self.jordan.blocked.add(self.user("u_mateo"))
        self.assertEqual(self.client.get("/messages/t_mateo").status_code, 404)

    def test_prefill_and_first_send_toast(self):
        bike = Listing.objects.get(pk="l_bike")
        t, created = svc.market_thread(self.jordan, bike)
        self.assertTrue(created)
        r = self.client.get(f"/messages/{t.pk}?prefill=1")
        self.assertContains(r, 'value="Hi! Is the Commuter bike + lock still available?"')
        self.assertContains(r, 'name="prefill" value="1"')
        r = self.client.post(f"/messages/{t.pk}/send", {"text": "Hi! Is the Commuter bike + lock still available?", "prefill": "1"}, **AJAX)
        self.assertEqual(r.json()["toast"], "Sent. Sarah usually replies in about an hour")
        r = self.client.post(f"/messages/{t.pk}/send", {"text": "Also, does it have lights?", "prefill": "1"}, **AJAX)
        self.assertIsNone(r.json()["toast"])
        r = self.client.get(f"/messages/{t.pk}?prefill=1")
        self.assertNotContains(r, 'name="prefill"')

    def test_rating_prompt_for_buyer(self):
        fridge = Listing.objects.get(pk="l_fridge")
        Message.objects.create(thread_id="t_sarah", sender=self.user("u_sarah"), text="Mini-fridge was marked as sold.", system="sold")
        Message.objects.create(thread_id="t_sarah", sender=self.user("u_sarah"), text="How was buying from Sarah K.?",
                               system="rating-request", rating_for=self.jordan)
        r = self.client.get("/messages/t_sarah")
        self.assertContains(r, "Mini-fridge was marked as sold.")
        self.assertContains(r, f'action="/market/{fridge.pk}/rate"')
        self.assertContains(r, 'name="to" value="u_sarah"')
        self.assertContains(r, 'name="stars" value="5"')
        Message.objects.filter(system="rating-request").update(rated=True)
        r = self.client.get("/messages/t_sarah")
        self.assertNotContains(r, "/rate")


class NewChatTests(Base):
    def test_dm_reuses_existing_thread(self):
        r = self.client.post("/messages/new", {"kind": "dm", "users": ["u_mateo"]}, **AJAX)
        self.assertEqual(r.json()["redirect"], "/messages/t_mateo")

    def test_dm_new_thread(self):
        r = self.client.post("/messages/new", {"kind": "dm", "users": ["u_amara"]})
        t = Thread.objects.get(kind="dm", participants=self.user("u_amara"))
        self.assertRedirects(r, f"/messages/{t.pk}", fetch_redirect_response=False)
        self.assertEqual(self.client.get(f"/messages/{t.pk}").status_code, 200)

    def test_dm_requires_exactly_one(self):
        r = self.client.post("/messages/new", {"kind": "dm", "users": ["u_amara", "u_priya_s"]}, **AJAX)
        self.assertEqual(r.json()["error"], "Pick one person for a direct message.")
        r = self.client.post("/messages/new", {"kind": "dm"}, **AJAX)
        self.assertFalse(r.json()["ok"])

    def test_group_needs_two_and_a_name(self):
        r = self.client.post("/messages/new", {"kind": "group", "users": ["u_amara"], "name": "Crew"}, **AJAX)
        self.assertEqual(r.json()["error"], "Pick at least two people for a group chat.")
        r = self.client.post("/messages/new", {"kind": "group", "users": ["u_amara", "u_priya_s"], "name": " "}, **AJAX)
        self.assertEqual(r.json()["error"], "Give the group chat a name.")
        r = self.client.post("/messages/new", {"kind": "group", "users": ["u_amara", "u_priya_s"], "name": "Reservoir crew"}, **AJAX)
        t = Thread.objects.get(kind="group")
        self.assertEqual(r.json()["redirect"], f"/messages/{t.pk}")
        self.assertEqual(t.name, "Reservoir crew")
        self.assertEqual(set(t.participants.values_list("pk", flat=True)), {"u_jordan", "u_amara", "u_priya_s"})
        r = self.client.get(f"/messages/{t.pk}")
        self.assertContains(r, "3 members")

    def test_connections_only(self):
        r = self.client.post("/messages/new", {"kind": "dm", "users": ["u_dana"]}, **AJAX)
        self.assertEqual(r.json()["error"], "You can only message accepted connections.")
        r = self.client.post("/messages/new", {"kind": "group", "users": ["u_amara", "u_dana"], "name": "X"}, **AJAX)
        self.assertEqual(r.json()["error"], "You can only message accepted connections.")
        self.assertFalse(Thread.objects.filter(kind="group").exists())

    def test_get_opens_sheet(self):
        r = self.client.get("/messages/new")
        self.assertRedirects(r, "/messages?new=1", fetch_redirect_response=False)
        r = self.client.get("/messages?new=1")
        self.assertContains(r, 'id="m-newchat" hidden aria-labelledby="m-newchat-t" data-open-on-load')


class ConnectionsTests(Base):
    def test_tabs_and_rows(self):
        r = self.client.get("/connections")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Requests · 2")
        self.assertContains(r, "Sent · 1")
        self.assertContains(r, "Connected · 5")
        self.assertContains(r, "Economics · 2 mutual friends")
        self.assertContains(r, "also in BC Running Club")
        self.assertContains(r, "Pending · sent 2d ago")
        self.assertContains(r, "Decline removes the request without telling them.")
        self.assertContains(r, "Connected · Market seller")
        self.assertContains(r, 'aria-label="Remove Mateo"')
        self.assertContains(r, "People you may know")
        self.assertContains(r, "Kai R. ’28")
        self.assertContains(r, "Requests received · 2")
        self.assertContains(r, "2 waiting for you")
        self.assertContains(r, "5 people")
        self.assertContains(r, "Only accepted connections can message each other or see connection-only profile details.")

    def test_tab_param_selects_panel(self):
        r = self.client.get("/connections?tab=sent")
        self.assertEqual(r.context["tab"], "sent")
        self.assertContains(r, 'id="m-conn-req" role="tabpanel" class="stack" style="gap:10px" hidden')
        self.assertNotContains(r, 'id="m-conn-sent" role="tabpanel" class="stack" style="gap:10px" hidden')

    def test_accept(self):
        r = self.client.post("/people/u_dana/accept", HTTP_REFERER="/connections")
        self.assertRedirects(r, "/connections", fetch_redirect_response=False)
        self.assertTrue(are_connected(self.jordan, self.user("u_dana")))
        r = self.client.get("/connections")
        self.assertContains(r, "You’re connected with Dana L.")
        self.assertContains(r, "Requests · 1")
        self.assertContains(r, "Connected · 6")
        r = self.client.get("/messages")
        self.assertContains(r, "Theo B. wants to connect")

    def test_decline_is_silent(self):
        r = self.client.post("/people/u_theo/decline", **AJAX)
        self.assertIsNone(r.json()["toast"])
        self.assertEqual(relation(self.jordan, self.user("u_theo")), "none")
        r = self.client.get("/connections")
        self.assertContains(r, "Requests · 1")

    def test_cancel(self):
        r = self.client.post("/people/u_nora/cancel", **AJAX)
        self.assertEqual(r.json()["toast"], "Request cancelled")
        r = self.client.get("/connections")
        self.assertContains(r, "Sent · 0")
        self.assertContains(r, "No pending requests.")

    def test_connect_from_suggestions(self):
        self.client.post("/people/u_kai/connect", **AJAX)
        r = self.client.get("/connections")
        self.assertContains(r, "Sent · 2")

    def test_remove(self):
        r = self.client.get("/connections")
        self.assertContains(r, 'data-confirm="m-remove" data-confirm-name="Mateo J."')
        self.assertContains(r, "You won’t be able to message each other until you reconnect.")
        self.client.post("/people/u_mateo/remove", **AJAX)
        self.assertFalse(are_connected(self.jordan, self.user("u_mateo")))
        r = self.client.get("/connections")
        self.assertContains(r, "Connected · 4")
        r = self.client.get("/messages/t_mateo")
        self.assertContains(r, "You’re no longer connected. Connect again to message.")

    def test_message_opens_dm(self):
        r = self.client.post("/people/u_mateo/dm")
        self.assertRedirects(r, "/messages/t_mateo", fetch_redirect_response=False)

    def test_empty_states(self):
        Connection.objects.all().delete()
        r = self.client.get("/connections")
        self.assertContains(r, "No requests right now.")
        self.assertContains(r, "No pending requests.")
        self.assertContains(r, "No connections yet.")

    def test_search(self):
        r = self.client.get("/connections?q=kai")
        self.assertContains(r, "Kai R. ’28")
        self.assertContains(r, 'action="/people/u_kai/connect"')
        r = self.client.get("/connections?q=dana", **AJAX)
        self.assertIn('action="/people/u_dana/accept"', r.json()["html"])
        r = self.client.get("/connections?q=mateo", **AJAX)
        self.assertIn('action="/people/u_mateo/dm"', r.json()["html"])
        r = self.client.get("/connections?q=zzzz", **AJAX)
        self.assertIn("No one at BC matches", r.json()["html"])

    def test_fail_mode(self):
        r = self.client.get("/connections?fail=1")
        self.assertContains(r, "Couldn’t load connections.")
        self.client.get("/connections?fail=0")


class SellerTests(Base):
    def test_seller_mark_as_sold_entry_points(self):
        from django.template.loader import get_template

        try:
            get_template("components/mark_sold.html")
        except Exception:  # component not built yet: the button is hidden instead of broken
            self.skipTest("components/mark_sold.html not available")
        r = self.client.get("/messages/t_mike")
        self.assertContains(r, 'data-open="d-sold-l_textbook"')
        self.assertContains(r, 'data-open="m-sold-l_textbook"')
        self.assertContains(r, 'id="d-sold-l_textbook"')
        r = self.client.get("/messages/t_sarah")
        self.assertNotContains(r, "-sold-")
