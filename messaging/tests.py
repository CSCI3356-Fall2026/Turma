"""Messages and Connections pages (spec §11.8) against the seeded dataset (spec §9)."""

from django.core.management import call_command
from django.test import TestCase

from accounts.models import Connection, User
from accounts.services import are_connected, relation, remove_connection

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
        self.assertContains(r, "Connection requests · 2")
        self.assertContains(r, "Dana L. and Theo B. want to connect")
        self.assertContains(r, 'aria-label="Connections, 2 requests"')
        self.assertContains(r, "Running tomorrow before class?")
        self.assertContains(r, "Direct ·")
        self.assertContains(r, "Groups ·")
        self.assertNotContains(r, 'value="market"')
        self.assertNotContains(r, 'value="club"')

    def test_filter_hides_other_kinds_but_keeps_banner(self):
        group = Thread.objects.create(kind="group", name="Study group", created_by=self.jordan)
        group.participants.add(self.jordan, self.user("u_mateo"), self.user("u_amara"))
        Message.objects.create(thread=group, sender=self.jordan, text="Study tonight?")
        r = self.client.get("/messages?filter=group")
        self.assertContains(r, 'data-k="dm" hidden')
        self.assertContains(r, f'data-k="group" href="/messages/{group.pk}"')
        self.assertContains(r, "Connection requests · 2")
        r = self.client.get("/messages?filter=dm")
        self.assertContains(r, 'data-k="group" hidden')
        self.assertNotContains(r, 'data-k="dm" hidden')
        r = self.client.get("/messages?filter=bogus")
        self.assertNotContains(r, " hidden href=")

    def test_empty_filter_says_so(self):
        """Issue #34: a filter with no chats shows an empty state, not a blank list."""
        r = self.client.get("/messages?filter=group")  # the seed has DMs but no group chats
        html = r.content.decode()
        mobile = html.split('data-m-empty="group"')[1].split(">")[0]
        self.assertNotIn("hidden", mobile)  # mobile: visible straight away
        self.assertIn('data-m-empty="dm" style="align-items:center;text-align:center;padding:32px 16px;gap:12px" hidden', html)
        self.assertContains(r, "No group chats yet.", count=2)  # mobile + desktop
        self.assertContains(r, 'data-f-empty="group" hidden')  # desktop: shown by the filter chip
        self.assertContains(r, 'data-fpane="d-msg-pane"')
        self.assertContains(r, 'id="d-msg-pane" data-k="dm"')
        self.assertContains(r, 'id="d-msg-pane-idle" hidden')

    def test_mobile_rows_keep_the_check_with_the_name_and_show_times(self):
        """Issue #39: mobile inbox rows show the time; request rows don't split the name and check."""
        r = self.client.get("/messages")
        self.assertContains(r, 'class="xs muted m-time"')
        r = self.client.get("/connections")
        self.assertContains(r, 'class="item card pad req-row"')
        self.assertContains(r, '<b class="who"><a href="/u/u_dana">')
        self.assertContains(r, 'class="row req-acts"')
        self.assertNotContains(r, "Received request row")  # the template comment never shows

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
        self.assertContains(r, "Couldn’t load messages.", count=2)  # mobile + the desktop list, not the pane too (#33)
        self.assertContains(r, "Retry")
        self.assertContains(r, "Select a conversation")
        self.client.get("/messages?fail=0")

    def test_fail_mode_on_home_and_clubs(self):
        """Issue #33: the event feed and the Clubs directory show an error and Retry, not a normal page."""
        self.client.get("/?fail=1")
        r = self.client.get("/")
        self.assertContains(r, "Couldn’t load events. Check your connection and try again.", count=2)
        self.assertNotContains(r, "No upcoming events yet")
        r = self.client.get("/clubs")
        self.assertContains(r, "Couldn’t load clubs. Check your connection and try again.", count=2)
        self.assertNotContains(r, 'href="/clubs/c_chess"')  # a club Jordan isn't in: only in the directory
        self.client.get("/?fail=0")
        r = self.client.get("/clubs")
        self.assertNotContains(r, "Couldn’t load clubs.")
        self.assertContains(r, 'href="/clubs/c_chess"')

    def test_desktop_selects_most_recent_without_marking_read(self):
        Thread.objects.exclude(pk="t_mateo").delete()
        r = self.client.get("/messages")
        self.assertEqual(r.context["selected_id"], "t_mateo")
        self.assertContains(r, 'data-auto-read="/messages/t_mateo/read"')
        self.assertEqual(svc.unread_count(self.jordan, Thread.objects.get(pk="t_mateo")), 1)
        self.client.post("/messages/t_mateo/read", **AJAX)
        self.assertEqual(svc.unread_count(self.jordan, Thread.objects.get(pk="t_mateo")), 0)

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
        self.assertContains(r, 'aria-label="Chat options"')
        self.assertContains(r, 'data-block="u_mateo"')
        self.assertContains(r, 'data-report="thread:t_mateo"')
        self.assertContains(r, "Today")


    def test_mute_toggle(self):
        t = Thread.objects.create(kind="group", name="Study group", created_by=self.jordan)
        t.participants.add(self.jordan, self.user("u_mateo"), self.user("u_amara"))
        self.client.post(f"/messages/{t.pk}/mute", {"muted": "1"})
        self.assertTrue(svc.is_muted(self.jordan, t))
        self.assertContains(self.client.get(f"/messages/{t.pk}"), ">Unmute</button>")
        self.client.post(f"/messages/{t.pk}/mute", {"muted": "0"})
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
        sent = Message.objects.get(thread_id="t_mateo", text="Yes, 7am at the gate")
        self.assertIn(f'<div class="bubble me" data-id="{sent.pk}">Yes, 7am at the gate</div>', data["html"])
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

    def test_group_members_can_send_with_one_connection_in_the_chat(self):
        amara = self.user("u_amara")
        priya = self.user("u_priya_s")
        remove_connection(amara, priya)
        response = self.client.post(
            "/messages/new", {"kind": "group", "users": [amara.pk, priya.pk], "name": "Study crew"}, **AJAX,
        )
        self.assertTrue(response.json()["ok"])
        chat = response.json()["redirect"]

        for member in (amara, priya):
            self.client.force_login(member)
            self.assertTrue(self.client.get(chat).context["can_send"])
            sent = self.client.post(f"{chat}/send", {"text": f"Hi from {member.name}"}, **AJAX)
            self.assertEqual(sent.status_code, 200)

        self.client.force_login(amara)
        remove_connection(amara, self.jordan)
        denied = self.client.post(f"{chat}/send", {"text": "No connection"}, **AJAX)
        self.assertEqual(denied.status_code, 400)
        self.assertEqual(denied.json()["error"], "Connect with at least one group member to send messages.")

    def test_block_between_group_members_still_prevents_sending(self):
        amara = self.user("u_amara")
        priya = self.user("u_priya_s")
        thread = svc.start_chat(self.jordan, "group", [amara.pk, priya.pk], "Study crew")
        priya.blocked.add(amara)
        self.client.force_login(amara)

        denied = self.client.post(f"/messages/{thread.pk}/send", {"text": "Blocked"}, **AJAX)
        self.assertEqual(denied.status_code, 400)
        self.assertFalse(thread.messages.exists())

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
    def test_both_layouts_have_selected_tabs_and_suggestions(self):
        response = self.client.get("/connections?tab=sent")
        html = response.content.decode()
        self.assertEqual(html.count("People you may know"), 2)
        for prefix in ("m", "d"):
            self.assertIn(f'data-tab="{prefix}-conn-sent"', html)
            self.assertIn(f'id="{prefix}-conn-req" role="tabpanel" class="stack" style="gap:10px" hidden', html)
            self.assertNotIn(f'id="{prefix}-conn-sent" role="tabpanel" class="stack" style="gap:10px" hidden', html)

    def test_row_actions_use_existing_ajax_feedback_and_reload(self):
        from html.parser import HTMLParser

        class Forms(HTMLParser):
            def __init__(self):
                super().__init__()
                self.forms = []

            def handle_starttag(self, tag, attrs):
                if tag == "form":
                    self.forms.append(dict(attrs))

        parser = Forms()
        parser.feed(self.client.get("/connections").content.decode())
        forms = [f for f in parser.forms if f.get("action", "").startswith("/people/")
                 and f["action"].rsplit("/", 1)[-1] in {"connect", "accept", "decline", "cancel", "remove", "dm"}]
        self.assertTrue(forms)
        for form in forms:
            self.assertIn("data-ajax", form)
            if not form["action"].endswith("/dm"):
                self.assertIn("data-reload", form)

    def test_tabs_and_rows(self):
        r = self.client.get("/connections")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Requests · 2")
        self.assertContains(r, "Sent · 1")
        self.assertContains(r, "Connected · 5")
        self.assertContains(r, "Economics · 2 mutual friends")
        self.assertContains(r, "Pending · sent 2d ago")
        self.assertContains(r, "Decline removes the request without telling them.")
        self.assertContains(r, "Connected")
        self.assertContains(r, 'aria-label="Remove Mateo"')
        self.assertContains(r, "People you may know")
        self.assertContains(r, "Kai R. ’28")
        self.assertContains(r, "Requests received · 2")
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
