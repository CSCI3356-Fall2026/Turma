"""Clubs pages and actions through the test client: what each kind of student sees and can post."""

from .tests import ClubBase, student
from . import services as svc


class DirectoryPageTests(ClubBase):
    def setUp(self):
        self.client.force_login(self.riley)

    def test_lists_clubs_with_join_button(self):
        svc.create_club(self.sam, name="Chess Club", category="Games & fandom", description="Weekly games.")
        r = self.client.get("/clubs")
        self.assertContains(r, "Heights Film Society")
        self.assertContains(r, "Chess Club")
        self.assertContains(r, f'action="/clubs/{self.club.pk}/join"')
        self.assertContains(r, "3 members")

    def test_search_and_category(self):
        svc.create_club(self.sam, name="Chess Club", category="Games & fandom", description="Weekly games.")
        r = self.client.get("/clubs", {"q": "chess"})
        self.assertContains(r, "Chess Club")
        self.assertNotContains(r, "Heights Film Society")
        r = self.client.get("/clubs", {"category": "Arts & creativity"})
        self.assertContains(r, "Heights Film Society")
        self.assertNotContains(r, "Chess Club")
        r = self.client.get("/clubs", {"q": "zzz"})
        self.assertContains(r, "No clubs match “zzz”")

    def test_your_clubs_tab(self):
        r = self.client.get("/clubs", {"tab": "mine"})
        self.assertContains(r, "You haven’t joined a club yet.")
        self.client.force_login(self.maya)
        r = self.client.get("/clubs", {"tab": "mine"})
        self.assertContains(r, "Heights Film Society")
        self.assertContains(r, ">Officer<")

    def test_navigation_links_to_clubs(self):
        r = self.client.get("/clubs")
        self.assertContains(r, 'href="/clubs" class="on" aria-current="page"')


class ClubPageTests(ClubBase):
    def url(self, suffix=""):
        return f"/clubs/{self.club.pk}{suffix}"

    def test_header_and_member_count_match_what_is_shown(self):
        """Issue #31: the role sits with the club facts, and the members count matches the list."""
        self.client.force_login(self.ava)  # president; Maya is an officer, Sam a member
        r = self.client.get(self.url())
        html = r.content.decode()
        acts = html.split('club-head-acts">')[1].split("</div>")[0]
        self.assertNotIn("badge", acts)  # no role badge among the buttons
        self.assertContains(r, 'class="sm club-you" style="margin-top:4px">You’re <span class="badge club-role">President</span>')
        self.assertContains(r, "Other members · 1", count=2)  # Sam only (both layouts)
        self.assertContains(r, f'href="/events/new?club={self.club.pk}"')  # officers can post an event
        self.client.force_login(self.sam)
        r = self.client.get(self.url())
        self.assertContains(r, '<span class="badge">a member</span>')
        self.assertNotContains(r, "/events/new?club=")
        self.client.force_login(self.riley)  # not a member: the full count, and the Join button
        r = self.client.get(self.url())
        self.assertContains(r, "Members · 3")
        self.assertContains(r, f'action="/clubs/{self.club.pk}/join"')

    def test_new_event_link_starts_as_the_club(self):
        self.client.force_login(self.ava)
        r = self.client.get(f"/events/new?club={self.club.pk}")
        self.assertContains(r, f'name="host" value="{self.club.pk}" checked')
        self.client.force_login(self.sam)  # can't post as the club: starts as yourself
        self.assertNotContains(self.client.get(f"/events/new?club={self.club.pk}"), " checked><span class=\"ev-host-av\"")

    def test_chat_members_can_post_without_connections(self):
        self.client.force_login(self.sam)
        self.assertContains(self.client.get(self.url()), self.url("/chat"))
        response = self.client.post(self.url("/chat"), {"text": "Hello club"})
        self.assertRedirects(response, self.url("/chat"))
        self.client.force_login(self.maya)
        self.assertContains(self.client.get(self.url("/chat")), "Hello club")

    def test_chat_hides_blocked_messages_and_requires_membership(self):
        self.client.force_login(self.sam)
        self.client.post(self.url("/chat"), {"text": "Hidden message"})
        self.maya.blocked.add(self.sam)
        self.client.force_login(self.maya)
        self.assertNotContains(self.client.get(self.url("/chat")), "Hidden message")
        self.client.post(self.url("/chat"), {"text": "Other hidden message"})
        self.client.force_login(self.sam)
        self.assertNotContains(self.client.get(self.url("/chat")), "Other hidden message")
        self.client.force_login(self.riley)
        self.assertEqual(self.client.get(self.url("/chat")).status_code, 404)
        self.assertEqual(self.client.post(self.url("/chat"), {"text": "No"}).status_code, 404)
        self.client.force_login(self.sam)
        self.client.post(self.url("/leave"))
        self.assertEqual(self.client.get(self.url("/chat")).status_code, 404)

    def test_chat_rejects_blank_message(self):
        self.client.force_login(self.sam)
        self.assertEqual(self.client.post(self.url("/chat"), {"text": "   "}).status_code, 400)

    def test_club_chat_shows_in_messages_with_unread(self):
        """Issue #58: club chats are listed in Messages, unread until the member opens the chat."""
        from messaging import services as msg

        self.client.force_login(self.sam)
        self.client.post(self.url("/chat"), {"text": "Screening Friday"})
        [row] = [r for r in msg.rows_for(self.maya) if r.href == self.url("/chat")]
        self.assertEqual((row.title, row.unread, row.filter_kind), ("Heights Film Society", 1, "group"))
        self.assertEqual(msg.unread_thread_count(self.maya), 1)
        self.client.force_login(self.maya)
        self.assertContains(self.client.get("/messages"), "Screening Friday")
        self.client.get(self.url("/chat"))
        self.assertEqual(msg.unread_thread_count(self.maya), 0)
        self.assertEqual(msg.rows_for(self.sam)[0].unread, 0)  # your own message isn't unread
        self.assertFalse([r for r in msg.rows_for(self.riley) if r.href == self.url("/chat")])  # not a member

    def test_club_page_lists_only_visible_upcoming_club_events(self):
        from events.tests import make, later
        from datetime import timedelta

        public = make(self.ava, title="Club open house", host_club_id=self.club.pk)
        private = make(self.ava, title="Members screening", host_club_id=self.club.pk, visibility="members")
        past = later(-2)
        make(self.ava, title="Past screening", host_club_id=self.club.pk, start=past, end=past + timedelta(hours=1))
        self.client.force_login(self.riley)
        response = self.client.get(self.url())
        self.assertContains(response, f'href="/events/{public.pk}"')
        self.assertNotContains(response, "Members screening")
        self.assertNotContains(response, "Past screening")
        self.client.force_login(self.sam)
        self.assertContains(self.client.get(self.url()), f'href="/events/{private.pk}"')

    def test_outsider_sees_leaders_but_not_members(self):
        self.client.force_login(self.riley)
        r = self.client.get(self.url())
        self.assertContains(r, "Heights Film Society")
        self.assertContains(r, "Thu 7pm, Devlin 008")
        self.assertContains(r, "Maya A.")  # officer, shown to everyone
        self.assertContains(r, "Secretary")
        self.assertNotContains(r, "Sam K.")  # plain member, members only
        self.assertContains(r, "Join to see who’s in the club.")
        self.assertContains(r, f'action="{self.url("/join")}"')

    def test_member_sees_everyone_and_can_leave(self):
        self.client.force_login(self.sam)
        r = self.client.get(self.url())
        self.assertContains(r, "Sam K.")
        self.assertContains(r, f'action="{self.url("/leave")}"')
        self.assertNotContains(r, f'action="{self.url("/join")}"')

    def test_president_has_no_leave_button(self):
        self.client.force_login(self.ava)
        r = self.client.get(self.url())
        self.assertContains(r, ">President<")
        self.assertNotContains(r, f'action="{self.url("/leave")}"')

    def test_unknown_club_is_404(self):
        self.client.force_login(self.riley)
        self.assertEqual(self.client.get("/clubs/c_nope").status_code, 404)

    def test_join_cancel_and_leave_through_the_page(self):
        self.client.force_login(self.riley)
        r = self.client.post(self.url("/join"), HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json()["state"], "joined")
        self.assertTrue(svc.is_member(self.riley, self.club))
        r = self.client.post(self.url("/join"), HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 400)
        self.client.post(self.url("/leave"))
        self.assertFalse(svc.is_member(self.riley, self.club))

        self.club.privacy = "request"
        self.club.save()
        r = self.client.post(self.url("/join"), HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json()["state"], "requested")
        self.assertContains(self.client.get(self.url()), "Requested")
        self.client.post(self.url("/cancel"))
        self.assertFalse(svc.has_requested(self.riley, self.club))

    def test_join_and_leave_update_profile_clubs(self):
        self.client.force_login(self.riley)
        profile = "/profile?tab=clubs"
        self.assertNotContains(self.client.get(profile), f'href="{self.url()}"')
        self.client.post(self.url("/join"))
        self.assertContains(self.client.get(profile), f'href="{self.url()}"')
        self.client.post(self.url("/leave"))
        self.assertNotContains(self.client.get(profile), f'href="{self.url()}"')

    def test_president_cannot_leave_through_the_page(self):
        self.client.force_login(self.ava)
        r = self.client.post(self.url("/leave"), HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 400)
        self.assertIn("president", r.json()["error"])

    def test_actions_need_post(self):
        self.client.force_login(self.riley)
        self.assertEqual(self.client.get(self.url("/join")).status_code, 405)


class CreateEditPageTests(ClubBase):
    def test_deleting_club_deletes_events_and_rsvps(self):
        from events.models import Event, RSVP, WaitlistEntry
        from events.tests import make

        event = make(self.ava, host_club_id=self.club.pk)
        other = make(self.ava, title="Personal event")
        RSVP.objects.create(event=event, user=self.sam)
        WaitlistEntry.objects.create(event=event, user=self.maya)
        self.client.force_login(self.ava)
        self.assertContains(self.client.get(f"/clubs/{self.club.pk}/edit"), "hosted events")
        self.client.post(f"/clubs/{self.club.pk}/delete")
        self.assertFalse(Event.objects.filter(pk=event.pk).exists())
        self.assertFalse(RSVP.objects.filter(event_id=event.pk).exists())
        self.assertFalse(WaitlistEntry.objects.filter(event_id=event.pk).exists())
        self.assertTrue(Event.objects.filter(pk=other.pk).exists())
    def test_start_a_club(self):
        self.client.force_login(self.riley)
        self.assertContains(self.client.get("/clubs/new"), "Start club")
        r = self.client.post("/clubs/new", {
            "name": "Chess Club", "category": "Games & fandom", "description": "Weekly games.",
            "meets": "Tue 8pm", "privacy": "request",
        })
        club = svc.Club.objects.get(name="Chess Club")
        self.assertRedirects(r, f"/clubs/{club.pk}")
        self.assertEqual(svc.role_of(self.riley, club), "president")
        self.assertTrue(club.needs_approval)

    def test_errors_keep_what_was_typed(self):
        self.client.force_login(self.riley)
        r = self.client.post("/clubs/new", {"name": "heights film society", "category": "Arts & creativity",
                                            "description": "My own take"})
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, "A club with that name already exists.", status_code=400)
        self.assertContains(r, "My own take", status_code=400)

    def test_only_officers_can_open_edit(self):
        url = f"/clubs/{self.club.pk}/edit"
        for who, code in ((self.riley, 404), (self.sam, 404), (self.maya, 200), (self.ava, 200)):
            with self.subTest(who=who.name):
                self.client.force_login(who)
                self.assertEqual(self.client.get(url).status_code, code)
        self.client.force_login(self.maya)
        self.assertNotContains(self.client.get(url), "Delete Heights Film Society")
        self.client.force_login(self.ava)
        self.assertContains(self.client.get(url), "Delete Heights Film Society")

    def test_edit_saves(self):
        self.client.force_login(self.maya)
        r = self.client.post(f"/clubs/{self.club.pk}/edit", {
            "name": "Heights Film Society", "category": "Arts & creativity", "description": "New words.",
            "meets": "Fri 6pm", "privacy": "open",
        })
        self.assertRedirects(r, f"/clubs/{self.club.pk}")
        self.club.refresh_from_db()
        self.assertEqual((self.club.description, self.club.meets), ("New words.", "Fri 6pm"))

    def test_officer_sees_edit_link(self):
        self.client.force_login(self.maya)
        self.assertContains(self.client.get(f"/clubs/{self.club.pk}"), f'href="/clubs/{self.club.pk}/edit"')
        self.client.force_login(self.sam)
        self.assertNotContains(self.client.get(f"/clubs/{self.club.pk}"), f'href="/clubs/{self.club.pk}/edit"')

    def test_only_president_deletes(self):
        self.client.force_login(self.maya)
        self.client.post(f"/clubs/{self.club.pk}/delete")
        self.assertTrue(svc.Club.objects.filter(pk=self.club.pk).exists())
        self.client.force_login(self.ava)
        r = self.client.post(f"/clubs/{self.club.pk}/delete", HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json()["redirect"], "/clubs")
        self.assertFalse(svc.Club.objects.filter(pk=self.club.pk).exists())


class ManagePageTests(ClubBase):
    def url(self, suffix=""):
        return f"/clubs/{self.club.pk}{suffix}"

    def test_only_officers_open_manage(self):
        for who, code in ((self.riley, 404), (self.sam, 404), (self.maya, 200), (self.ava, 200)):
            with self.subTest(who=who.name):
                self.client.force_login(who)
                self.assertEqual(self.client.get(self.url("/manage")).status_code, code)

    def test_officer_sees_requests_and_approves(self):
        self.club.privacy = "request"
        self.club.save()
        svc.join(self.riley, self.club)
        req = self.club.join_requests.get()
        self.client.force_login(self.maya)
        r = self.client.get(self.url())
        self.assertContains(r, '<span class="msg-count">1</span>')
        r = self.client.get(self.url("/manage"))
        self.assertContains(r, "Riley T.")
        self.assertContains(r, self.url(f"/requests/{req.pk}/approve"))
        self.client.post(self.url(f"/requests/{req.pk}/approve"))
        self.assertTrue(svc.is_member(self.riley, self.club))

    def test_officer_controls_are_limited(self):
        self.client.force_login(self.maya)
        r = self.client.get(self.url("/manage"))
        self.assertContains(r, self.url(f"/members/{self.sam.pk}/remove"))
        self.assertNotContains(r, self.url(f"/members/{self.ava.pk}/remove"))
        self.assertNotContains(r, "/role")
        self.assertNotContains(r, "/president")
        r = self.client.post(self.url(f"/members/{self.sam.pk}/role"), {"role": "officer"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(svc.role_of(self.sam, self.club), "member")

    def test_president_promotes_with_title_and_hands_over(self):
        self.client.force_login(self.ava)
        r = self.client.get(self.url("/manage"))
        self.assertContains(r, self.url(f"/members/{self.sam.pk}/role"))
        self.assertContains(r, self.url(f"/members/{self.maya.pk}/remove"))
        r = self.client.post(self.url(f"/members/{self.sam.pk}/role"), {"role": "officer", "title": "Treasurer"},
                             HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.json()["toast"], "Sam K. is the Treasurer")
        self.client.post(self.url(f"/members/{self.sam.pk}/president"))
        self.assertEqual(svc.role_of(self.sam, self.club), "president")
        self.assertEqual(svc.role_of(self.ava, self.club), "officer")

    def test_remove_through_the_page(self):
        self.client.force_login(self.maya)
        self.client.post(self.url(f"/members/{self.sam.pk}/remove"))
        self.assertFalse(svc.is_member(self.sam, self.club))
        r = self.client.post(self.url(f"/members/{self.ava.pk}/remove"), HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 400)


class AnnouncementAndNotificationTests(ClubBase):
    def url(self, suffix=""):
        return f"/clubs/{self.club.pk}{suffix}"

    def test_officer_posts_and_members_are_notified(self):
        self.client.force_login(self.maya)
        self.assertContains(self.client.get(self.url()), self.url("/announcements"))
        self.client.post(self.url("/announcements"), {"text": "Screening Thursday"})
        self.assertContains(self.client.get(self.url()), "Screening Thursday")
        for who in (self.ava, self.sam):
            n = who.notifications.get()
            self.assertEqual((n.kind, n.text, n.href), ("club_announcement", "New announcement in Heights Film Society", self.url()))
        self.assertFalse(self.maya.notifications.exists())  # not for your own post
        self.assertFalse(self.riley.notifications.exists())  # not a member

    def test_members_cannot_post_or_delete(self):
        a = svc.announce(self.maya, self.club, "Hello")
        self.client.force_login(self.sam)
        self.assertNotContains(self.client.get(self.url()), self.url("/announcements"))
        r = self.client.post(self.url("/announcements"), {"text": "Hi"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 400)
        self.client.post(self.url(f"/announcements/{a.pk}/delete"))
        self.assertTrue(self.club.announcements.exists())
        self.client.force_login(self.ava)
        self.client.post(self.url(f"/announcements/{a.pk}/delete"))
        self.assertFalse(self.club.announcements.exists())

    def test_requests_notify_officers_and_approval_notifies_student(self):
        self.club.privacy = "request"
        self.club.save()
        svc.join(self.riley, self.club)
        for who in (self.ava, self.maya):
            n = who.notifications.get()
            self.assertEqual((n.text, n.href), ("Riley T. asked to join Heights Film Society", self.url("/manage")))
        self.assertFalse(self.sam.notifications.exists())
        svc.approve_request(self.maya, self.club, self.club.join_requests.get().pk)
        self.assertEqual(self.riley.notifications.get().href, self.url())

    def test_channel_setting_is_respected(self):
        self.sam.notify_clubs = "email"
        self.sam.save()
        svc.announce(self.maya, self.club, "Hello")
        self.assertFalse(self.sam.notifications.exists())

    def test_settings_lists_clubs(self):
        self.client.force_login(self.sam)
        self.assertContains(self.client.get("/settings"), 'name="notify_clubs"')


class PhotoTests(ClubBase):
    """Club profile photos: officers upload or remove one; files are checked before saving."""

    def setUp(self):
        import tempfile

        from django.test import override_settings
        self.media = tempfile.TemporaryDirectory()
        self.override = override_settings(MEDIA_ROOT=self.media.name)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        self.media.cleanup()

    def upload(self, name="logo.png", data=b"\x89PNG\r\n\x1a\nfake", **post):
        from django.core.files.uploadedfile import SimpleUploadedFile
        return self.client.post(f"/clubs/{self.club.pk}/photo",
                                {"action": "upload", "photo": SimpleUploadedFile(name, data), **post})

    def test_officer_uploads_and_removes(self):
        self.client.force_login(self.maya)
        r = self.upload()
        self.assertEqual(r.status_code, 200)
        self.club.refresh_from_db()
        self.assertTrue(self.club.photo.name.startswith(f"club_photos/{self.club.pk}-"))
        self.assertEqual(r.json()["photo_url"], self.club.photo_url)
        r = self.client.post(f"/clubs/{self.club.pk}/photo", {"action": "remove"})
        self.assertEqual(r.json()["photo_url"], "")
        self.club.refresh_from_db()
        self.assertFalse(self.club.photo)

    def test_members_and_outsiders_cannot(self):
        for who in (self.sam, self.riley):
            self.client.force_login(who)
            self.assertEqual(self.upload().status_code, 403)
        self.club.refresh_from_db()
        self.assertFalse(self.club.photo)

    def test_only_images_under_5_mb(self):
        self.client.force_login(self.maya)
        self.assertEqual(self.upload(name="page.html", data=b"<script>").status_code, 400)
        self.assertEqual(self.upload(data=b"x" * (4 * 1024 * 1024 + 1)).status_code, 400)
        r = self.client.post(f"/clubs/{self.club.pk}/photo", {"action": "upload"})
        self.assertEqual(r.status_code, 400)

    def test_get_is_not_allowed(self):
        self.client.force_login(self.maya)
        self.assertEqual(self.client.get(f"/clubs/{self.club.pk}/photo").status_code, 405)
