"""Events frontend: cards and their RSVP states, the /events list, the event page, the create and
edit forms, the profile "Events" tab, and the Past views (Home, My Events, profile)."""

from datetime import datetime, timedelta

from core.clock import ET

from accounts.models import Connection
from events import services as svc
from events.cards import BANNER_COLORS, banner_color
from events.models import RSVP, Event, WaitlistEntry
from events.tests import EventTestBase, ago, form, later, make, student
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


class AccessLossRsvpTests(EventTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.me)

    def test_hidden_event_can_only_be_cancelled_by_its_own_attendee(self):
        going = make(self.host, visibility="connections", capacity=1)
        waiting = make(self.host, visibility="connections", capacity=1)
        RSVP.objects.create(event=going, user=self.me)
        WaitlistEntry.objects.create(event=going, user=self.friend)
        RSVP.objects.create(event=waiting, user=self.friend)
        WaitlistEntry.objects.create(event=waiting, user=self.me)

        for event in (going, waiting):
            self.assertEqual(self.client.get(f"/events/{event.pk}").status_code, 404)
            response = self.client.post(f"/events/{event.pk}/rsvp/cancel", **FETCH)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("going", response.json())
            self.assertNotIn("waitlist_position", response.json())
            self.assertEqual(self.client.post(f"/events/{event.pk}/rsvp/cancel", **FETCH).status_code, 404)
        self.assertFalse(RSVP.objects.filter(user=self.me).exists())
        self.assertFalse(WaitlistEntry.objects.filter(user=self.me).exists())
        self.assertTrue(RSVP.objects.filter(event=going, user=self.friend).exists())

    def test_block_releases_seats_in_both_directions(self):
        for host, attendee in ((self.host, self.me), (self.me, self.host)):
            event = make(host, capacity=1)
            RSVP.objects.create(event=event, user=attendee)
            WaitlistEntry.objects.create(event=event, user=self.friend)

        response = self.client.post(f"/people/{self.host.pk}/block", **FETCH)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(RSVP.objects.exclude(user=self.friend).exists())
        self.assertEqual(RSVP.objects.filter(user=self.friend).count(), 2)

    def test_disconnect_promotes_the_first_eligible_student(self):
        Connection.objects.create(from_user=self.host, to_user=self.me, status=Connection.ACCEPTED)
        restricted = make(self.host, visibility="connections", capacity=1)
        public = make(self.host)
        RSVP.objects.create(event=restricted, user=self.friend)
        RSVP.objects.create(event=public, user=self.friend)
        WaitlistEntry.objects.create(event=restricted, user=self.stranger)
        WaitlistEntry.objects.create(event=restricted, user=self.me)
        self.client.force_login(self.friend)

        response = self.client.post(f"/people/{self.host.pk}/remove", **FETCH)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(restricted.rsvps.values_list("user_id", flat=True)), [self.me.pk])
        self.assertFalse(restricted.waitlist.exists())
        self.assertFalse(self.stranger.notifications.exists())
        self.assertTrue(public.rsvps.filter(user=self.friend).exists())

    def test_leaving_or_being_removed_from_a_club_releases_restricted_rsvps(self):
        from clubs import services as clubs

        for action in ("leave", "remove"):
            with self.subTest(action=action):
                club = clubs.create_club(self.host, name=f"Films {action}", category="Arts & creativity",
                                         description="Films.")
                clubs.join(self.me, club)
                clubs.join(self.friend, club)
                restricted = make(self.host, host_club_id=club.pk, visibility="members", capacity=1)
                public = make(self.host, host_club_id=club.pk)
                waiting = make(self.host, host_club_id=club.pk, visibility="members", capacity=1)
                RSVP.objects.create(event=restricted, user=self.me)
                RSVP.objects.create(event=public, user=self.me)
                RSVP.objects.create(event=waiting, user=self.friend)
                WaitlistEntry.objects.create(event=restricted, user=self.friend)
                WaitlistEntry.objects.create(event=waiting, user=self.me)
                self.client.force_login(self.me if action == "leave" else self.host)
                path = "leave" if action == "leave" else f"members/{self.me.pk}/remove"

                response = self.client.post(f"/clubs/{club.pk}/{path}", **FETCH)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(list(restricted.rsvps.values_list("user_id", flat=True)), [self.friend.pk])
                self.assertTrue(public.rsvps.filter(user=self.me).exists())
                self.assertFalse(waiting.waitlist.filter(user=self.me).exists())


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
        self.assertNotIn("gasson-day.jpg", html)
        self.assertIn('<div class="ev-banner ev-banner-type %s" aria-hidden="true"><span>Late night study</span></div>'
                      % banner_color(["Coding"]), html)
        self.assertIn('href="/events/%s"' % ev.pk, html)
        self.assertIn('href="/u/%s"' % self.host.pk, html)
        self.assertIn("Coffee and bagels…", html)
        self.assertIn('<span class="ev-tag">Coding</span><span class="ev-tag">Music</span>', html)
        self.assertIn("0 going", html)

    def test_banner_color_follows_the_first_tag(self):
        # Every event with the same first tag shares a color; no tags means maroon ("").
        self.assertEqual(banner_color(["Running", "Music"]), banner_color(["Running"]))
        self.assertIn(banner_color(["Running"]), BANNER_COLORS)
        self.assertEqual(banner_color([]), "")
        self.assertGreater(len({banner_color([t]) for t in ["Running", "Music", "Coding", "Art", "Film", "Food"]}), 1)

    def test_a_flyer_replaces_the_colored_banner(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        ev = make(self.host, title="Poster night", interest_tags=["Art"])
        ev.flyer = SimpleUploadedFile("f.png", b"png", content_type="image/png")
        ev.save()
        html = self.page()
        self.assertIn('<div class="ev-banner has-flyer"><img src="%s" alt="Flyer for Poster night"' % ev.flyer_url, html)
        self.assertNotIn("ev-banner-type", html)
        self.assertIn('<div class="ev-banner has-flyer"><img src="%s"' % ev.flyer_url, self.page(f"/events/{ev.pk}"))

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

    def test_edit_form_hides_selected_tags_and_separates_delete(self):
        """Issue #29: selected tags aren't repeated under Recently used, and Delete sits apart."""
        ev = make(self.me, interest_tags=["Anime", "Comics"])
        html = self.client.get(f"/events/{ev.pk}/edit").content.decode()
        recent = html[html.index("Recently used"):html.index(">Popular<")]
        self.assertIn('data-tag-chip="Anime" aria-pressed="false" hidden', recent)
        self.assertIn('data-tag-chip="Comics" aria-pressed="false" hidden', recent)
        delete = html[html.index('class="ev-delete"'):]
        self.assertLess(html.index("Save changes"), html.index('class="ev-delete"'))  # after the form, not beside Save
        self.assertIn("Danger zone", delete)
        self.assertIn('class="link ev-delete-link" data-ev-delete-ask', delete)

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
        self.assertContains(self.client.get("/profile?tab=upcoming"), "Events you RSVP to or host will show up here.")
        r = self.client.get(f"/u/{self.host.pk}?tab=upcoming")
        self.assertContains(r, "isn’t going to or hosting any upcoming events you can see.")

    def test_hosted_events_are_listed_including_club_ones(self):
        from clubs import services as clubs

        club = clubs.create_club(self.me, name="Chess Club", category="Games & fandom", description="Chess.")
        personal = make(self.me, title="My study night", start=later(1))
        as_club = make(self.me, title="Chess ladder", host_club_id=club.pk, start=later(2))
        members = make(self.me, title="Members blitz", host_club_id=club.pk, visibility="members", start=later(3))
        going = make(self.host, title="Trivia night", start=later(4))
        RSVP.objects.create(event=going, user=self.me)
        make(self.me, title="Already over", start=later(0, 0) - timedelta(days=2))
        r = self.client.get("/profile?tab=upcoming")
        self.assertEqual(list(r.context["upcoming_events"]), [personal, as_club, members, going])  # soonest first
        self.client.force_login(self.host)  # connected to me, but not in the club
        r = self.client.get(f"/u/{self.me.pk}?tab=upcoming")
        self.assertEqual(list(r.context["upcoming_events"]), [personal, as_club, going])  # not the members-only one

    def test_waitlist_shows_on_own_profile_only(self):
        ev = make(self.stranger, title="Sold-out show")
        WaitlistEntry.objects.create(event=ev, user=self.me)
        self.assertEqual(list(self.client.get("/profile?tab=upcoming").context["upcoming_events"]), [ev])
        self.client.force_login(self.host)  # connected to me
        self.assertEqual(list(self.client.get(f"/u/{self.me.pk}?tab=upcoming").context["upcoming_events"]), [])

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


class PastViewTests(EventTestBase):
    """A fresh account's Past views: Home ?past=1, the My Events Past tab and the profile switch."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.me)
        self.recent = make(self.host, title="Recent concert", start=ago(2))
        self.upcoming = make(self.host, title="Upcoming trivia")
        self.expired = make(self.host, title="Long gone", start=ago(40))

    def test_home_switches_between_upcoming_and_past(self):
        html = self.client.get("/").content.decode()
        self.assertIn('title="Upcoming trivia"', html)
        self.assertNotIn('title="Recent concert"', html)
        self.assertIn('href="/?past=1"', html)
        html = self.client.get("/?past=1").content.decode()
        self.assertIn('title="Recent concert"', html)
        self.assertNotIn('title="Upcoming trivia"', html)
        self.assertNotIn("Long gone", html)
        self.assertIn('class="ev-card is-past"', html)
        self.assertIn("Ended", html)
        self.assertIn('<a href="/?past=1" class="on" aria-current="page">Past 30 days</a>', html)
        self.assertIn('href="/?tab=for_you&amp;past=1"', html)  # tabs keep the Past view
        self.assertIn('<input type="hidden" name="past" value="1">', html)  # and so does the filter form

    def test_home_past_keeps_tab_and_filters_and_has_its_own_empty_state(self):
        html = self.client.get("/?tab=all&q=nothing-matches&past=1").content.decode()
        self.assertIn("No matching events", html)
        self.assertIn('href="/?tab=all&amp;q=nothing-matches"', html)  # back to Upcoming, same filters
        Event.objects.all().delete()
        html = self.client.get("/?past=1").content.decode()
        self.assertIn("No past events", html)
        self.assertIn("See upcoming events", html)
        self.assertNotIn("Create an event</a>", html)

    def test_home_friends_tab_includes_past_events(self):
        RSVP.objects.create(event=self.recent, user=self.friend)
        Connection.objects.create(from_user=self.me, to_user=self.friend, status="accepted")
        self.assertIn('title="Recent concert"', self.client.get("/?tab=friends&past=1").content.decode())

    def test_my_events_past_tab(self):
        hosted = make(self.me, title="My workshop", start=ago(5))
        RSVP.objects.create(event=self.recent, user=self.me)
        html = self.client.get("/events?tab=past").content.decode()
        self.assertIn('href="/events?tab=past" class="on"', html)
        self.assertIn('title="Recent concert"', html)
        self.assertIn('title="My workshop"', html)
        self.assertLess(html.index('title="Recent concert"'), html.index('title="My workshop"'))  # newest first
        self.assertNotIn('title="Upcoming trivia"', self.client.get("/events?tab=past").content.decode())
        hosted.delete()
        RSVP.objects.all().delete()
        self.assertContains(self.client.get("/events?tab=past"), "Events you went to or hosted show up here for 30 days")

    def test_profile_events_tab_has_upcoming_and_past(self):
        RSVP.objects.create(event=self.recent, user=self.me)
        RSVP.objects.create(event=self.upcoming, user=self.me)
        html = self.client.get("/profile?tab=upcoming").content.decode()
        self.assertIn('id="d-pe-past" role="tabpanel" class="stack" hidden', html)
        self.assertIn('data-param="events"', html)
        self.assertIn('title="Recent concert"', html)  # rendered in the (hidden) Past panel
        html = self.client.get("/profile?tab=upcoming&events=past").content.decode()
        self.assertIn('id="d-pe-upcoming" role="tabpanel" class="stack" hidden', html)
        self.assertNotIn('id="d-pe-past" role="tabpanel" class="stack" hidden', html)

    def test_profile_past_lists_rsvps_and_hosted_events(self):
        from clubs import services as clubs

        self.assertContains(self.client.get("/profile?tab=upcoming&events=past"),
                            "Events you went to or hosted show up here for 30 days after they end.")
        club = clubs.create_club(self.me, name="Chess Club", category="Games & fandom", description="Chess.")
        mine = make(self.me, title="I hosted this", start=ago(4))
        as_club = make(self.me, title="Club blitz", host_club_id=club.pk, start=ago(6))
        RSVP.objects.create(event=self.recent, user=self.me)
        r = self.client.get("/profile?tab=upcoming&events=past")
        self.assertEqual([c.event for c in r.context["past_cards"]], [self.recent, mine, as_club])  # newest first

    def test_other_profile_past_respects_visibility(self):
        Connection.objects.create(from_user=self.me, to_user=self.friend, status="accepted")
        private = make(self.host, title="Hosts friends only", visibility="connections", start=ago(3))
        RSVP.objects.create(event=self.recent, user=self.friend)
        RSVP.objects.create(event=private, user=self.friend)
        html = self.client.get(f"/u/{self.friend.pk}?tab=upcoming&events=past").content.decode()
        self.assertIn('title="Recent concert"', html)
        self.assertNotIn("Hosts friends only", html)  # me isn't connected to the host


class CalendarPageTests(EventTestBase):
    """/calendar for a fresh account (demo clock: Friday Oct 17, 2025)."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.me)

    def page(self, query=""):
        r = self.client.get("/calendar" + query)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_empty_calendar_opens_on_today(self):
        html = self.page()
        self.assertIn("October 2025", html)
        self.assertIn('Friday, October 17 <span class="badge gold">Today</span>', html)
        self.assertIn('href="/calendar?date=2025-10-17" aria-current="date"', html)
        self.assertIn("Nothing on your calendar this day.", html)
        self.assertIn("Nothing else is happening this day.", html)
        self.assertIn("The calendar looks back 30 days.", html)
        self.assertIn('<a class="side-link on" href="/calendar" aria-current="page">', html)

    def test_day_shows_your_events_before_also_happening(self):
        start = datetime(2025, 10, 20, 12, tzinfo=ET)
        going = make(self.host, title="Lunch talk", start=start)
        RSVP.objects.create(event=going, user=self.me)
        make(self.me, title="My workshop", start=start + timedelta(hours=6))
        make(self.host, title="Open mic", start=start + timedelta(hours=8))
        make(self.stranger, title="Private party", start=start, visibility="connections")
        html = self.page("?date=2025-10-20")
        self.assertIn("Monday, October 20", html)
        self.assertIn("Your events · 2", html)
        self.assertIn("Also happening · 1", html)
        yours, others = html.index("Your events · 2"), html.index("Also happening · 1")
        for title in ("Lunch talk", "My workshop"):
            self.assertTrue(yours < html.index(f'title="{title}"') < others, title)
        self.assertGreater(html.index('title="Open mic"'), others)
        self.assertNotIn("Private party", html)
        self.assertIn('href="/calendar">Today</a>', html)
        self.assertIn(", 2 events of yours, 1 other", html)  # the day's label in the grid

    def test_rsvp_syncs_calendar_and_profile_and_links_to_the_host(self):
        event = make(self.host, title="Campus tour", start=datetime(2025, 10, 20, 12, tzinfo=ET))
        event_url = f"/events/{event.pk}"
        calendar_url = "/calendar?date=2025-10-20"
        profile_url = "/profile?tab=upcoming"
        host_url = f"/u/{self.host.pk}"

        self.assertTrue(self.client.post(f"{event_url}/rsvp", **FETCH).json()["ok"])
        self.assertContains(self.client.get(profile_url), f'href="{event_url}"')
        calendar = self.client.get(calendar_url)
        self.assertEqual([card.event for card in calendar.context["your_cards"]], [event])
        self.assertContains(calendar, f'class="ev-host" href="{host_url}"', count=2)
        self.assertContains(self.client.get(host_url), self.host.name)

        self.assertTrue(self.client.post(f"{event_url}/rsvp/cancel", **FETCH).json()["ok"])
        self.assertNotContains(self.client.get(profile_url), f'href="{event_url}"')
        calendar = self.client.get(calendar_url)
        self.assertEqual(calendar.context["your_cards"], [])
        self.assertEqual([card.event for card in calendar.context["other_cards"]], [event])

    def test_past_day_within_30_days_shows_ended_events(self):
        make(self.host, title="Last week's show", start=datetime(2025, 10, 10, 19, tzinfo=ET))
        html = self.page("?date=2025-10-10")
        self.assertIn('class="ev-card is-past"', html)
        self.assertIn("You didn’t have anything on this day.", html)

    def test_lookback_stops_at_30_days(self):
        html = self.page("?date=2025-08-01")  # moved up to the earliest day kept
        self.assertIn("Wednesday, September 17", html)
        self.assertIn("September 2025", html)
        self.assertNotIn('aria-label="Previous month"', html)
        self.assertIn('<span class="cal-day off" title="The calendar looks back 30 days"><span class="cal-n">16</span>', html)
        self.assertNotIn('href="/calendar?date=2025-09-16"', html)
        html = self.page("?date=2025-10-05")
        self.assertIn('href="/calendar?date=2025-09-17" aria-label="Previous month"', html)
        self.assertIn('href="/calendar?date=2025-11-01" aria-label="Next month"', html)

    def test_bad_date_falls_back_to_today(self):
        self.assertIn("Friday, October 17", self.page("?date=nope"))

    def test_my_events_links_to_the_calendar_on_mobile(self):
        self.assertIn('<a class="iconbtn" href="/calendar" aria-label="Calendar">', self.client.get("/events").content.decode())


class GuestListTests(EventTestBase):
    """#55: the people managing an event see who's going and who's waiting; nobody else does."""

    HEADING = 'id="d-guests-t"'

    def page_for(self, user, ev):
        self.client.force_login(user)
        return self.client.get(f"/events/{ev.pk}").content.decode()

    def test_the_poster_of_a_personal_event_sees_going_and_waitlist(self):
        ev = make(self.host, capacity=1)
        RSVP.objects.create(event=ev, user=self.me)
        WaitlistEntry.objects.create(event=ev, user=self.friend)
        html = self.page_for(self.host, ev)
        self.assertIn("Going · 1</h2>", html)
        self.assertIn('href="/u/%s">%s</a>' % (self.me.pk, self.me.name), html)
        self.assertIn("Waitlist · 1</h2>", html)
        self.assertIn("#1</span>", html)
        self.assertIn('href="/u/%s">%s</a>' % (self.friend.pk, self.friend.name), html)

    def test_attendees_and_other_students_never_get_the_list(self):
        ev = make(self.host, capacity=1)
        RSVP.objects.create(event=ev, user=self.me)
        WaitlistEntry.objects.create(event=ev, user=self.friend)
        for viewer in (self.me, self.friend, self.stranger):
            self.assertIsNone(svc.guest_list(viewer, ev))
            self.assertNotIn(self.HEADING, self.page_for(viewer, ev))

    def test_empty_state_and_no_waitlist_without_one(self):
        ev = make(self.host)
        html = self.page_for(self.host, ev)
        self.assertIn("No RSVPs yet.", html)
        self.assertNotIn("Waitlist ·", html)

    def test_every_current_club_officer_sees_it_whoever_posted(self):
        from clubs import services as clubs

        club = clubs.create_club(self.host, name="Chess Club", category="Games & fandom", description="Chess.")
        for u in (self.me, self.friend, self.stranger):
            clubs.join(u, club)
        clubs.set_role(self.host, club, self.friend, "officer")
        clubs.set_role(self.host, club, self.me, "officer")
        ev = make(self.friend, title="Fall Showcase", host_club_id=club.pk)
        RSVP.objects.create(event=ev, user=self.stranger)
        for manager in (self.friend, self.me, self.host):  # poster, another officer, the president
            self.assertIn(self.HEADING, self.page_for(manager, ev), manager)
        self.assertNotIn(self.HEADING, self.page_for(self.stranger, ev))  # a plain member
        clubs.set_role(self.host, club, self.me, "member")
        self.assertNotIn(self.HEADING, self.page_for(self.me, ev))
        self.assertIsNone(svc.guest_list(self.me, ev))

    def test_waitlist_positions_match_and_move_up_after_a_cancel(self):
        third = student("third")
        ev = make(self.host, capacity=1)
        RSVP.objects.create(event=ev, user=self.me)
        WaitlistEntry.objects.create(event=ev, user=self.friend)
        WaitlistEntry.objects.create(event=ev, user=third)
        guests = svc.guest_list(self.host, ev)
        self.assertEqual([(g.user, g.position) for g in guests.waitlist], [(self.friend, 1), (third, 2)])
        self.assertEqual([svc.waitlist_position(u, ev) for u in (self.friend, third)], [1, 2])
        svc.cancel_rsvp(self.me, ev)  # friend is promoted, third moves up
        guests = svc.guest_list(self.host, ev)
        self.assertEqual([g.user for g in guests.going], [self.friend])
        self.assertEqual([(g.user, g.position) for g in guests.waitlist], [(third, 1)])

    def test_blocked_students_are_counted_but_not_named(self):
        from accounts.services import block

        from clubs import services as clubs

        club = clubs.create_club(self.host, name="Run Club", category="Sports & fitness", description="Runs.")
        clubs.join(self.me, club)
        clubs.set_role(self.host, club, self.me, "officer")
        ev = make(self.host, host_club_id=club.pk)
        RSVP.objects.create(event=ev, user=self.friend)
        RSVP.objects.create(event=ev, user=self.stranger)
        block(self.me, self.stranger)  # the officer blocked one guest; the event stays public
        guests = svc.guest_list(self.me, ev)
        self.assertEqual([g.user for g in guests.going], [self.friend])
        self.assertEqual(guests.going_count, ev.going)
        html = self.page_for(self.me, ev)
        self.assertIn("Going · 2</h2>", html)
        self.assertIn("+1 not shown (blocked)", html)
        self.assertNotIn(self.stranger.name, html)

    def test_deleted_accounts_drop_off_and_the_waitlist_moves_up(self):
        from accounts.services import delete_user_account

        ev = make(self.host, capacity=1)
        RSVP.objects.create(event=ev, user=self.me)
        WaitlistEntry.objects.create(event=ev, user=self.friend)
        delete_user_account(self.me)
        guests = svc.guest_list(self.host, ev)
        self.assertEqual([g.user for g in guests.going], [self.friend])
        self.assertEqual(guests.waitlist, [])


class EventPageLayoutTests(EventTestBase):
    """#25: the event page's side column (RSVP, host, who's going) and the map link."""

    def page_for(self, user, ev):
        self.client.force_login(user)
        return self.client.get(f"/events/{ev.pk}").content.decode()

    def test_attendance_names_connections_and_counts_everyone_else(self):
        from accounts.services import block

        ev = make(self.stranger, capacity=4)
        blocked = student("blocked")
        waiting = student("waiting")
        Connection.objects.create(from_user=self.me, to_user=self.friend, status="accepted")
        Connection.objects.create(from_user=self.me, to_user=waiting, status="accepted")
        for u in (self.me, self.friend, self.host, blocked):
            RSVP.objects.create(event=ev, user=u)
        WaitlistEntry.objects.create(event=ev, user=waiting)
        block(self.me, blocked)
        a = svc.attendance(self.me, ev)
        self.assertEqual(a.connections, [self.friend])  # never the viewer, never the waitlist
        self.assertEqual(a.others, 1)                    # host counts; the blocked student doesn't

    def test_who_is_going_on_the_page(self):
        ev = make(self.stranger)
        html = self.page_for(self.me, ev)
        self.assertIn("No one’s going yet.", html)
        RSVP.objects.create(event=ev, user=self.host)
        self.assertIn("1 going. None of your connections yet.", self.page_for(self.me, ev))
        Connection.objects.create(from_user=self.me, to_user=self.friend, status="accepted")
        RSVP.objects.create(event=ev, user=self.friend)
        html = self.page_for(self.me, ev)
        self.assertIn(f'href="/u/{self.friend.pk}"', html)
        self.assertIn("+1 other going", html)
        self.assertNotIn('id="d-guests-t"', html)

    def test_managers_get_the_guest_list_instead(self):
        ev = make(self.host)
        html = self.page_for(self.host, ev)
        self.assertIn('id="d-guests-t"', html)
        self.assertNotIn("Who’s going", html)

    def test_one_rsvp_button_per_layout_and_a_map_link(self):
        ev = make(self.host, location="O'Neill Library, 3rd floor")
        html = self.page_for(self.me, ev)
        self.assertEqual(html.count(f'action="/events/{ev.pk}/rsvp"'), 2)  # phone card + desktop side column
        self.assertEqual(html.count("data-ev-count"), 2)
        self.assertIn("https://www.google.com/maps/search/?api=1&amp;query=O%27Neill+Library%2C+3rd+floor+near+Boston+College", html)

    def test_host_card_links_to_the_student_or_the_club(self):
        from clubs import services as clubs

        ev = make(self.host)
        self.assertIn(f'class="item ev-host-row" href="/u/{self.host.pk}"', self.page_for(self.me, ev))
        club = clubs.create_club(self.host, name="Chess Club", category="Games & fandom", description="Chess.")
        club_ev = make(self.host, host_club_id=club.pk)
        html = self.page_for(self.me, club_ev)
        self.assertIn(f'class="item ev-host-row" href="/clubs/{club.pk}"', html)
        self.assertIn(f"Club · posted by {self.host.name}", html)


class ConnectionsGoingCardTests(EventTestBase):
    """#54: event cards show the viewer's connections who are going, without a query per card."""

    def setUp(self):
        super().setUp()
        self.pals = [student(f"pal{i}", f"Pal{i} P.") for i in range(5)]
        for u in self.pals:
            Connection.objects.create(from_user=self.me, to_user=u, status="accepted")

    def view(self, ev):
        from events.cards import card_view

        return card_view(self.me, ev)

    def going(self, ev, *users, minutes_apart=1):
        start = svc.now()
        for i, u in enumerate(users):
            RSVP.objects.create(event=ev, user=u, created_at=start + timedelta(minutes=i * minutes_apart))

    def test_no_connections_going_shows_nothing(self):
        ev = make(self.host)
        self.going(ev, self.stranger)
        c = self.view(ev)
        self.assertEqual((c.friends, c.friends_more, c.friends_line), ([], 0, ""))
        self.client.force_login(self.me)
        self.assertNotIn('class="ev-friends"', self.client.get("/").content.decode())

    def test_one_connection(self):
        ev = make(self.host)
        self.going(ev, self.pals[0])
        c = self.view(ev)
        self.assertEqual(c.friends, [self.pals[0]])
        self.assertEqual(c.friends_line, "Pal0 P. is going")

    def test_three_newest_first_and_more(self):
        ev = make(self.host)
        self.going(ev, *self.pals)  # pal4 RSVP'd last
        c = self.view(ev)
        self.assertEqual(c.friends, [self.pals[4], self.pals[3], self.pals[2]])
        self.assertEqual(c.friends_more, 2)
        self.assertEqual(c.friends_line, "Pal4 P. and 4 other connections going")
        two = make(self.host)
        self.going(two, self.pals[0], self.pals[1])
        self.assertEqual(self.view(two).friends_line, "Pal1 P. and 1 other connection going")

    def test_blocked_waitlisted_and_self_never_appear(self):
        from accounts.services import block

        ev = make(self.host, capacity=3)
        self.going(ev, self.me, self.pals[0], self.pals[1])
        WaitlistEntry.objects.create(event=ev, user=self.pals[2])
        block(self.me, self.pals[1])
        c = self.view(ev)
        self.assertEqual(c.friends, [self.pals[0]])
        self.assertEqual(c.friends_line, "Pal0 P. is going")

    def test_cards_render_the_stack(self):
        ev = make(self.host, title="Open mic")
        self.going(ev, *self.pals)
        self.client.force_login(self.me)
        html = self.client.get("/").content.decode()
        self.assertIn('<span class="av s ev-stack-more">+2</span>', html)
        self.assertIn("Pal4 P. and 4 other connections going", html)

    def test_queries_do_not_grow_with_the_number_of_cards(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from clubs import services as clubs
        from events.cards import card_views

        club = clubs.create_club(self.host, name="Chess Club", category="Games & fandom", description="Chess.")

        def count(n):
            Event.objects.all().delete()
            for i in range(n):
                ev = make(self.host if i % 2 else self.stranger, title=f"E{i}", capacity=2,
                          host_club_id=club.pk if i % 3 == 0 else None)
                self.going(ev, self.pals[i % 5], self.pals[(i + 1) % 5])
                WaitlistEntry.objects.create(event=ev, user=self.me)
            events = list(svc.visible_events(self.me))
            self.assertEqual(len(events), n)
            with CaptureQueriesContext(connection) as q:
                views = card_views(self.me, events)
                [(v.card.state, v.card.host_name, v.card.waitlist_position, v.friends_line) for v in views]
            return len(q)

        small, large = count(2), count(8)
        self.assertEqual(small, large)
        self.assertLessEqual(small, 12)
