"""Events frontend: cards and their RSVP states, the /events list, the event page, the create and
edit forms, and the profile "Upcoming" tab."""

from datetime import timedelta

from accounts.models import Connection
from events.models import RSVP, Event, WaitlistEntry
from events.tests import EventTestBase, form, later, make
from events.views import blurb

FETCH = {"HTTP_X_REQUESTED_WITH": "fetch"}


class ClubEventIntegrationTests(EventTestBase):
    def test_club_officer_hosts_members_event(self):
        from clubs import services as clubs

        club = clubs.create_club(self.host, name="Chess Club", category="Games & fandom", description="Chess.")
        clubs.join(self.me, club)
        self.client.force_login(self.host)
        self.assertContains(self.client.get("/events/new"), "Chess Club")
        response = self.client.post("/events/create", form(host=club.pk, visibility="members"), **FETCH)
        self.assertEqual(response.status_code, 200)
        event_id = response.json()["event_id"]
        self.client.force_login(self.me)
        self.assertContains(self.client.get(f"/events/{event_id}"), "Chess Club")
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.get(f"/events/{event_id}").status_code, 404)
        response = self.client.post("/events/create", form(host=club.pk), **FETCH)
        self.assertEqual(response.status_code, 400)

    def test_membership_and_officer_changes_update_event_access(self):
        from clubs import services as clubs

        club = clubs.create_club(self.host, name="Film Club", category="Arts & creativity", description="Films.")
        clubs.join(self.me, club)
        event = make(self.host, title="Club screening", host_club_id=club.pk, visibility="members")
        self.client.force_login(self.me)
        self.assertEqual(self.client.get(f"/events/{event.pk}").status_code, 200)
        self.assertEqual(self.client.get(f"/events/{event.pk}/edit").status_code, 404)
        clubs.set_role(self.host, club, self.me, "officer")
        self.assertEqual(self.client.get(f"/events/{event.pk}/edit").status_code, 200)
        clubs.set_role(self.host, club, self.me, "member")
        clubs.leave(self.me, club)
        self.assertEqual(self.client.get(f"/events/{event.pk}").status_code, 404)


class BlurbTests(EventTestBase):
    def test_cuts_after_the_first_sentence(self):
        self.assertEqual(blurb("Free coffee. Bring a friend."), ("Free coffee…", True))

    def test_long_first_sentence_is_cut_on_a_word(self):
        text, cut = blurb("word " * 40 + "end.")
        self.assertTrue(cut)
        self.assertTrue(text.endswith("word…"))
        self.assertLessEqual(len(text), 79)

    def test_short_description_is_left_alone(self):
        self.assertEqual(blurb("Just one sentence."), ("Just one sentence.", False))
        self.assertEqual(blurb(""), ("", False))


class CardStateTests(EventTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.me)

    def page(self, url="/"):
        return self.client.get(url).content.decode()

    def test_card_basics(self):
        ev = make(self.host, title="Late night study", description="Coffee and bagels. Bring notes.",
                  interest_tags=["Coding", "Music"])
        html = self.page()
        self.assertIn('id="d-ev-%s"' % ev.pk, html)
        self.assertIn('id="m-ev-%s"' % ev.pk, html)
        self.assertIn("img/landing/gasson-day.jpg", html)
        self.assertIn('href="/events/%s"' % ev.pk, html)
        self.assertIn('href="/u/%s"' % self.host.pk, html)
        self.assertIn("Coffee and bagels…", html)
        self.assertIn('<span class="ev-tag">Coding</span><span class="ev-tag">Music</span>', html)
        self.assertIn("0 going", html)

    def test_open(self):
        ev = make(self.host, capacity=30)
        html = self.page()
        self.assertIn('action="/events/%s/rsvp"' % ev.pk, html)
        self.assertIn("ev-btn-fill", html)
        self.assertIn("0/30 going", html)

    def test_full_offers_the_waitlist(self):
        ev = make(self.host, capacity=1)
        RSVP.objects.create(event=ev, user=self.friend)
        html = self.page()
        self.assertIn("1/1 going", html)
        self.assertIn("Join waitlist", html)
        r = self.client.post(f"/events/{ev.pk}/rsvp", **FETCH).json()
        self.assertEqual((r["state"], r["waitlist_position"]), ("waitlist", 1))

    def test_waitlisted_shows_place_in_line_and_can_leave(self):
        ev = make(self.host, capacity=1)
        RSVP.objects.create(event=ev, user=self.friend)
        WaitlistEntry.objects.create(event=ev, user=self.stranger)
        WaitlistEntry.objects.create(event=ev, user=self.me)
        html = self.page()
        self.assertIn("Waitlist #2", html)
        self.assertIn('action="/events/%s/rsvp/cancel" data-ajax data-rsvp data-confirm="d-ev-leave"' % ev.pk, html)
        self.assertIn('id="d-ev-leave"', html)

    def test_going_cancels_after_a_confirm(self):
        ev = make(self.host)
        RSVP.objects.create(event=ev, user=self.me)
        html = self.page()
        self.assertIn('data-confirm="d-ev-cancel"', html)
        self.assertIn('id="d-ev-cancel"', html)
        self.assertIn("1 going", html)

    def test_host_sees_edit(self):
        ev = make(self.me)
        self.assertIn('href="/events/%s/edit"' % ev.pk, self.page())

    def test_past_event_page_shows_ended(self):
        start = later(-3)
        ev = make(self.host, start=start, end=start + timedelta(hours=1))
        html = self.page(f"/events/{ev.pk}")
        self.assertIn(">Ended<", html)

    def test_cancel_promotes_and_redraws(self):
        ev = make(self.host, capacity=1)
        RSVP.objects.create(event=ev, user=self.me)
        WaitlistEntry.objects.create(event=ev, user=self.friend)
        r = self.client.post(f"/events/{ev.pk}/rsvp/cancel", **FETCH).json()
        self.assertEqual((r["state"], r["going"]), ("full", 1))


class PageTests(EventTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.me)

    def test_event_page_and_hidden_events(self):
        ev = make(self.host, title="Open mic", location="Hillside", description="Sign up at the door.")
        r = self.client.get(f"/events/{ev.pk}")
        self.assertContains(r, "Open mic")
        self.assertContains(r, "Hillside")
        hidden = make(self.stranger, visibility="connections")
        self.assertEqual(self.client.get(f"/events/{hidden.pk}").status_code, 404)

    def test_rsvp_and_cancel_update_profile_and_event_page(self):
        event = make(self.host, title="Trivia night")
        url = f"/events/{event.pk}"
        self.assertContains(self.client.get(url), f'action="{url}/rsvp"')
        self.assertTrue(self.client.post(f"{url}/rsvp", **FETCH).json()["ok"])
        self.assertContains(self.client.get("/profile?tab=upcoming"), "Trivia night")
        self.assertTrue(self.client.post(f"{url}/rsvp/cancel", **FETCH).json()["ok"])
        self.assertNotContains(self.client.get("/profile?tab=upcoming"), "Trivia night")

    def test_nav_and_new_event_buttons(self):
        html = self.client.get("/events").content.decode()
        self.assertIn('href="/events" aria-current="page"', html)
        self.assertIn('<a class="btn" href="/events/new" data-ev-overlay', html)       # sidebar
        self.assertIn('<a href="/events/new" class="plus" data-ev-overlay', html)       # mobile +

    def test_your_events_tabs(self):
        going, waiting, mine = make(self.host, title="Going one"), make(self.host, title="Waiting one", capacity=1), make(self.me, title="Hosting one")
        RSVP.objects.create(event=going, user=self.me)
        RSVP.objects.create(event=waiting, user=self.friend)
        WaitlistEntry.objects.create(event=waiting, user=self.me)
        for tab, title in (("going", "Going one"), ("waitlist", "Waiting one"), ("hosting", "Hosting one")):
            html = self.client.get(f"/events?tab={tab}").content.decode()
            self.assertIn(title, html)
            for other in {"Going one", "Waiting one", "Hosting one"} - {title}:
                self.assertNotIn(f'title="{other}"', html)


class FormTests(EventTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.me)

    def test_new_form_renders(self):
        r = self.client.get("/events/new")
        self.assertContains(r, 'action="/events/create"')
        self.assertContains(r, 'name="tags" value="Running"')
        self.assertContains(r, "Post event")
        self.assertContains(r, 'type="date"')                      # native pickers (Apple's on iPhone)
        self.assertContains(r, 'type="time" value=')
        self.assertContains(r, 'max="22:30"')
        self.assertContains(r, "Set an end time")
        self.assertContains(r, 'ev-end-slot" data-end-slot data-off')  # no end time: empty slot

    def test_overlay_returns_just_the_form(self):
        html = self.client.get("/events/new?overlay=1").content.decode()
        self.assertTrue(html.lstrip().startswith("<form"))
        self.assertNotIn("<html", html)
        self.assertIn('data-ev-close', html)

    def test_default_length_is_one_hour(self):
        html = self.client.get("/events/new?overlay=1").content.decode()
        import re
        start = re.search(r'name="start" value="([^"]+)"', html).group(1)
        end = re.search(r'name="end" value="([^"]+)"', html).group(1)
        from datetime import datetime
        self.assertEqual(datetime.fromisoformat(end) - datetime.fromisoformat(start), timedelta(hours=1))

    def test_tag_sections_popular_and_recent(self):
        make(self.me, interest_tags=["Anime", "Comics"])
        html = self.client.get("/events/new?overlay=1").content.decode()
        recent = html.index("Recently used")
        popular = html.index(">Popular<")
        self.assertLess(recent, popular)
        self.assertIn('data-tag-chip="Anime"', html[recent:popular])
        self.assertIn("Search all tags", html)
        self.assertEqual(html[popular:html.index("Search all tags")].count("data-tag-chip="), 10)

    def test_latest_start_is_10_30_pm(self):
        def post(start_h, start_m, length):
            start = later(3).replace(hour=start_h, minute=start_m)
            return self.client.post("/events/create", {
                "title": "Late", "location": "Here", "tags": ["Parties"], "visibility": "public",
                "start": start.strftime("%Y-%m-%dT%H:%M"), "end": (start + length).strftime("%Y-%m-%dT%H:%M"),
            }, **FETCH)
        self.assertEqual(post(22, 30, timedelta(hours=1)).status_code, 200)
        r = post(22, 35, timedelta(minutes=30))
        self.assertEqual(r.json()["errors"]["start"], "Events can start at 10:30 PM at the latest.")

    def test_events_end_the_same_day(self):
        start = later(3).replace(hour=21, minute=0)
        r = self.client.post("/events/create", {
            "title": "Overnight", "location": "Here", "tags": ["Parties"], "visibility": "public",
            "start": start.strftime("%Y-%m-%dT%H:%M"), "end": (start + timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M"),
        }, **FETCH)
        self.assertEqual(r.json()["errors"]["end"], "Events must end on the same day they start.")

    def test_edit_shows_end_switch_on_for_custom_length(self):
        ev = make(self.me)  # 2 hours long
        self.assertContains(self.client.get(f"/events/{ev.pk}/edit?overlay=1"), "data-end-toggle checked")

    def test_create_through_the_form_fields(self):
        start = later(3)
        r = self.client.post("/events/create", {
            "title": "Pickup soccer", "location": "Shea Field", "description": "Bring cleats.",
            "start": start.strftime("%Y-%m-%dT%H:%M"),
            "end": (start + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
            "tags": ["Sports"], "capacity": "20", "price": "", "price_note": "", "visibility": "public",
        }, **FETCH).json()
        self.assertTrue(r["ok"])
        ev = Event.objects.get(pk=r["event_id"])
        self.assertEqual((ev.title, ev.capacity, ev.interest_tags), ("Pickup soccer", 20, ["Sports"]))

    def test_errors_come_back_per_field(self):
        r = self.client.post("/events/create", {"title": "", "location": "", "visibility": "public"}, **FETCH)
        self.assertEqual(r.status_code, 400)
        self.assertIn("title", r.json()["errors"])

    def test_edit_form_prefills_and_saves(self):
        ev = make(self.me, title="Old title", capacity=10)
        r = self.client.get(f"/events/{ev.pk}/edit")
        self.assertContains(r, 'value="Old title"')
        self.assertContains(r, 'value="10"')
        self.assertContains(r, "data-ev-delete-ask")
        r = self.client.post(f"/events/{ev.pk}/edit", {"title": "New title"}, **FETCH).json()
        self.assertTrue(r["ok"])
        ev.refresh_from_db()
        self.assertEqual(ev.title, "New title")

    def test_only_managers_can_open_edit(self):
        ev = make(self.host)
        self.assertEqual(self.client.get(f"/events/{ev.pk}/edit").status_code, 404)


class ProfileUpcomingTests(EventTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.me)
        # Activity tabs on someone else's profile need a connection.
        Connection.objects.create(from_user=self.me, to_user=self.host, status="accepted")

    def test_own_profile_lists_rsvps_as_cards(self):
        ev = make(self.host, title="Trivia night")
        RSVP.objects.create(event=ev, user=self.me)
        html = self.client.get("/profile?tab=upcoming").content.decode()
        self.assertIn('id="d-ev-%s"' % ev.pk, html)
        self.assertIn("Trivia night", html)
        self.assertNotIn("once Events launches", html)

    def test_empty_states(self):
        self.assertContains(self.client.get("/profile?tab=upcoming"), "Events you RSVP to will show up here.")
        r = self.client.get(f"/u/{self.host.pk}?tab=upcoming")
        self.assertContains(r, "hasn’t RSVP’d to any upcoming events you can see.")

    def test_other_profile_shows_their_rsvps(self):
        ev = make(self.stranger, title="Board games")
        RSVP.objects.create(event=ev, user=self.host)
        html = self.client.get(f"/u/{self.host.pk}?tab=upcoming").content.decode()
        self.assertIn("Board games", html)


class ClubHostingTests(EventTestBase):
    """Posting as a club through the real clubs feature (clubs/event_directory.py)."""

    def setUp(self):
        super().setUp()
        from clubs.models import Club, Membership
        self.club = Club.objects.create(id="c_test", name="Test Running Club", initials="TR", category="Sports & fitness",
                                        description="Runs.")
        Membership.objects.create(club=self.club, user=self.me, role=Membership.OFFICER)
        Membership.objects.create(club=self.club, user=self.friend, role=Membership.MEMBER)
        self.client.force_login(self.me)

    def post(self, user, **extra):
        self.client.force_login(user)
        start = later(3)
        data = {"title": "Club run", "location": "Plex", "tags": ["Running"], "visibility": "public",
                "start": start.strftime("%Y-%m-%dT%H:%M"),
                "end": (start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"), **extra}
        return self.client.post("/events/create", data, **FETCH)

    def test_officer_sees_post_as_choice(self):
        html = self.client.get("/events/new?overlay=1").content.decode()
        self.assertIn("Post as", html)
        self.assertIn('name="host" value="c_test"', html)
        self.assertIn("Test Running Club", html)

    def test_member_does_not(self):
        self.client.force_login(self.friend)
        html = self.client.get("/events/new?overlay=1").content.decode()
        self.assertNotIn('name="host"', html)

    def test_officer_posts_as_club_and_card_shows_club(self):
        r = self.post(self.me, host="c_test")
        self.assertTrue(r.json()["ok"])
        ev = Event.objects.get(pk=r.json()["event_id"])
        self.assertEqual(ev.host_club_id, "c_test")
        html = self.client.get("/").content.decode()
        self.assertIn('href="/clubs/c_test"', html)
        self.assertIn(">Test Running Club<", html)

    def test_member_cannot_post_as_club(self):
        r = self.post(self.friend, host="c_test")
        self.assertEqual(r.status_code, 400)
        self.assertIn("host_club_id", r.json()["errors"])

    def test_members_only_events(self):
        ev = Event.objects.get(pk=self.post(self.me, host="c_test", visibility="members").json()["event_id"])
        self.client.force_login(self.friend)       # a member sees it
        self.assertEqual(self.client.get(f"/events/{ev.pk}").status_code, 200)
        self.client.force_login(self.stranger)     # a non-member doesn't
        self.assertEqual(self.client.get(f"/events/{ev.pk}").status_code, 404)

    def test_other_officers_can_edit_club_events(self):
        from clubs.models import Membership
        ev = Event.objects.get(pk=self.post(self.me, host="c_test").json()["event_id"])
        Membership.objects.filter(club=self.club, user=self.friend).update(role=Membership.OFFICER)
        self.client.force_login(self.friend)
        self.assertEqual(self.client.get(f"/events/{ev.pk}/edit").status_code, 200)
