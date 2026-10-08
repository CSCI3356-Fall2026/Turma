"""Events pages (spec §11.5): overview, all events (+ paging / count), detail, create, alerts."""

from datetime import timedelta

from django.core.management import call_command
from django.test import TestCase

from accounts.models import Notification, User
from core import clock

from . import services as svc
from .models import Event, EventAlert

AJAX = {"HTTP_X_REQUESTED_WITH": "fetch"}


class EventsPagesTest(TestCase):
    def setUp(self):
        call_command("seed", verbosity=0)
        self.jordan = User.objects.get(pk="u_jordan")
        self.client.force_login(self.jordan)

    def tearDown(self):
        clock.reset()

    def login(self, uid: str) -> User:
        u = User.objects.get(pk=uid)
        self.client.force_login(u)
        return u

    def new_event(self, **over):
        data = {"title": "Late study jam", "type": "Study", "when": "tomorrow", "where": "Fulton 310",
                "description": "Bring notes.", "price": "", "capacity": "", "visibility": "public"}
        data.update(over)
        return self.client.post("/events/new", data)

    # ---------------------------------------------------------------- /events

    def test_overview_renders_both_layouts(self):
        r = self.client.get("/events")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        acoustic = Event.objects.get(pk="e_acoustic")
        # Mobile: hero = soonest tonight match, going line, rows, view more.
        self.assertIn("Acoustic Night at The Rat", html)
        self.assertIn(svc.going_line(self.jordan, acoustic), html)
        self.assertIn("Fri 7–10pm · ", html)
        self.assertIn('href="/events/e_modsocial"', html)
        self.assertIn("View more events", html)
        self.assertIn('href="/search?scope=events"', html)
        self.assertIn('aria-label="My calendar"', html)
        for label in ("List", "Calendar", "Map", "Tonight", "This weekend", "Free", "Music"):
            self.assertIn(f">{label}<", html)
        self.assertIn(svc.usual_area(self.jordan), html)
        # Desktop overview.
        self.assertIn("Happening this week", html)
        self.assertIn("Your events", html)
        self.assertIn("Open my calendar", html)
        self.assertIn("Post an event", html)
        self.assertIn('href="/events/e_acoustic/event.ics" download data-toast="Calendar file downloaded"', html)
        self.assertIn("Fri Oct 17 · 7–10pm · The Rat, Lower · Hosted by Music Club", html)
        self.assertIn('id="rsvp-d-e_acoustic-desk"', html)

    def test_overview_filters_and_empty_state(self):
        area = svc.usual_area(self.jordan)
        top = svc.filter_events(self.jordan, svc.EventFilters(when="weekend", areas=(area,)))[0]
        html = self.client.get(f"/events?f=1&when=weekend&area={area}").content.decode()
        self.assertIn(f'class="flyer" href="/events/{top.pk}"', html)
        # Deselected When → all upcoming; Free excludes the $5 watch party.
        html = self.client.get("/events?f=1&free=1").content.decode()
        self.assertNotIn('href="/events/e_watch"', html.split('id="m-ev-cal"')[0])
        # Music tonight → acoustic only.
        html = self.client.get("/events?f=1&when=tonight&type=Music").content.decode()
        listing = html.split('id="m-ev-list"')[1].split('id="m-ev-cal"')[0]
        self.assertIn("/events/e_acoustic", listing)
        self.assertNotIn("/events/e_modsocial", listing)
        # Nothing matches → empty state.
        clock.advance(timedelta(days=1))  # Saturday: nothing musical tonight
        html = self.client.get("/events?f=1&when=tonight&type=Music").content.decode()
        self.assertIn("No events match these filters.", html)
        self.assertIn("Clear filters", html)

    def test_overview_calendar_and_map_views(self):
        html = self.client.get("/events?view=cal&day=2025-10-18").content.decode()
        cal = html.split('id="m-ev-cal"')[1].split('id="m-ev-map"')[0]
        self.assertIn("Watch party vs. Wake Forest", cal)
        self.assertIn("view=cal", cal)
        html = self.client.get("/events?view=map&f=1").content.decode()
        self.assertIn('data-f="Lower"', html)
        self.assertIn("left:45%;top:65%", html)

    def test_fail_mode_shows_error_state(self):
        html = self.client.get("/events?fail=1").content.decode()
        self.assertIn("Couldn’t load events.", html)
        self.assertIn("Retry", html)
        html = self.client.get("/events/all").content.decode()
        self.assertIn("Couldn’t load events.", html)
        r = self.client.get("/events/all/page?page=2", **AJAX)
        self.assertEqual(r.status_code, 503)
        self.client.get("/events?fail=0")
        self.assertNotIn("Couldn’t load events.", self.client.get("/events/all").content.decode())

    # ---------------------------------------------------------------- /events/all

    def test_all_events_default_this_week_and_paging(self):
        expected = svc.filter_events(self.jordan, svc.EventFilters(when="thisWeek"))
        r = self.client.get("/events/all")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn(f"{len(expected)} events match", html)
        self.assertIn("Loading more…", html)
        self.assertIn("Loading more events…", html)
        self.assertIn("Back to overview", html)
        self.assertIn("Alert me to new matches", html)
        self.assertIn('data-count-label="Show {n} events"', html)
        self.assertIn(f"Show {len(expected)} events", html)
        self.assertIn("/events/all/page?f=1&amp;when=thisWeek&amp;page=2&amp;uid=m", html)
        self.assertEqual(html.count('class="card evcard"'), 6)  # 3 mobile + 3 desktop

        # Walk the JSON pages to the end.
        seen = 3
        url = "/events/all/page?f=1&when=thisWeek&page=2&uid=m"
        while url:
            data = self.client.get(url, **AJAX).json()
            n = data["html"].count('class="card evcard"')
            self.assertLessEqual(n, 3)
            seen += n
            url = data["next"]
        self.assertEqual(seen, len(expected))

    def test_all_events_page_end_and_filters(self):
        data = self.client.get("/events/all/page?f=1&type=Music&page=1&uid=d", **AJAX).json()
        self.assertIn("Acoustic Night at The Rat", data["html"])
        self.assertEqual(data["next"], "")
        self.assertIn('id="rsvp-d-e_acoustic-card"', data["html"])
        html = self.client.get("/events/all?f=1&type=Service&price=paid").content.decode()
        self.assertIn("No events match. Try clearing a filter.", html)
        html = self.client.get("/events/all?f=1&type=Music").content.decode()
        self.assertIn("You’re all caught up.", html)
        self.assertIn("1 event matches", html)

    def test_live_count(self):
        r = self.client.get("/events/count?f=1&type=Academic")
        expected = len(svc.filter_events(self.jordan, svc.EventFilters(types=("Academic",))))
        self.assertEqual(r.json()["count"], expected)
        self.assertGreater(expected, 0)
        self.assertEqual(self.client.get("/events/count?f=1&area=Mods").json()["count"],
                         len(svc.filter_events(self.jordan, svc.EventFilters(areas=("Mods",)))))
        self.assertEqual(self.client.get("/events/count").json()["count"],
                         len(svc.filter_events(self.jordan, svc.EventFilters(when="thisWeek"))))

    def test_alert_switch_saves_filters_and_notifies(self):
        r = self.client.post("/events/alert", {"f": "1", "type": "Study", "on": "1"}, **AJAX)
        self.assertEqual(r.json()["toast"], "We’ll let you know when new events match.")
        self.assertEqual(EventAlert.objects.filter(user=self.jordan).count(), 1)
        html = self.client.get("/events/all?f=1&type=Academic").content.decode()
        self.assertNotIn('class="switch on" data-name="on"', html)
        self.login("u_amara")
        self.new_event(title="Exam cram")
        n = Notification.objects.filter(user=self.jordan, text__contains="Exam cram").first()
        self.assertIsNotNone(n)
        self.login("u_jordan")
        self.client.post("/events/alert", {"f": "1", "type": "Study", "on": "0"}, **AJAX)
        self.assertFalse(EventAlert.objects.filter(user=self.jordan).exists())

    # ---------------------------------------------------------------- /events/<id>

    def test_detail_page(self):
        r = self.client.get("/events/e_acoustic")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        for s in ("Fri Oct 17 · 7–10pm", "The Rat, Lower", "Free · BC ID required", "Hosted by <b>Music Club</b>",
                  "Do I need my BC ID?", "Yes, bring your BC ID.", "ev-comments-e_acoustic", "Add a comment",
                  "You’re going", 'data-confirm="m-cancel-rsvp"', "Cancel your RSVP?", "Cancel RSVP", "Keep",
                  'href="/clubs/c_music"', "data-share", 'action="/events/e_acoustic/interested"',
                  "Back to overview", 'id="rsvp-d-e_acoustic-desk"', "Calendar file downloaded"):
            self.assertIn(s, html)
        friends = svc.friends_going(self.jordan, Event.objects.get(pk="e_acoustic"))
        self.assertIn(svc.friends_count_line(len(friends), 42), html)

    def test_detail_no_comments_and_comment_post(self):
        html = self.client.get("/events/e_fair").content.decode()
        self.assertIn("No comments yet. Ask the host anything.", html)
        r = self.client.post("/events/e_fair/comment", {"text": "Where on the Quad?"}, **AJAX)
        self.assertTrue(r.json()["ok"])
        self.assertIn("Where on the Quad?", self.client.get("/events/e_fair").content.decode())

    def test_detail_host_manage_rsvps(self):
        html = self.client.get("/events/e_pancakes").content.decode()
        self.assertIn("Manage RSVPs", html)
        self.assertIn('id="m-rsvps"', html)
        self.assertIn('id="d-rsvps"', html)
        self.assertIn('href="/events/e_pancakes/rsvps.csv"', html)
        self.assertIn("Export CSV", html)
        self.assertIn("Amara K. ’29", html)
        # Club officer (Jordan runs Running Club) also gets the RSVP list.
        self.assertIn("Manage RSVPs", self.client.get("/events/e_run_weekly").content.decode())
        self.assertNotIn("Manage RSVPs", self.client.get("/events/e_fair").content.decode())

    def test_detail_not_found(self):
        r = self.client.get("/events/e_nope")
        self.assertEqual(r.status_code, 404)
        self.assertIn("This event isn’t available.", r.content.decode())
        self.assertIn("Browse events", r.content.decode())

    def test_interested_toggle(self):
        r = self.client.post("/events/e_fair/interested", **AJAX)
        self.assertEqual(r.json()["toast"], "Saved to your calendar as Interested")
        self.assertIn('aria-pressed="true" aria-label="Interested"', self.client.get("/events/e_fair").content.decode())

    # ---------------------------------------------------------------- RSVP, waitlist, host notifications

    def test_rsvp_waitlist_promotion(self):
        amara = User.objects.get(pk="u_amara")
        ev = svc.create_event(amara, svc.NewEvent(
            title="Tiny dinner", type="Social", start=clock.now() + timedelta(days=1), end=None,
            place="Walsh lobby", description="One seat.", capacity="1"))
        r = self.client.post(f"/events/{ev.pk}/rsvp", {"style": "cta", "uid": "m"}, **AJAX)
        self.assertEqual(r.json()["state"], "going")
        self.assertTrue(Notification.objects.filter(user=amara, kind="rsvp_to_your_event", text__contains="Tiny dinner").exists())
        mateo = self.login("u_mateo")
        html = self.client.get(f"/events/{ev.pk}").content.decode()
        self.assertIn("Join waitlist", html)
        self.assertIn("0 spots left", html)
        r = self.client.post(f"/events/{ev.pk}/rsvp", {"style": "cta", "uid": "m"}, **AJAX)
        self.assertEqual(r.json()["state"], "waitlist")
        self.assertIn("On the waitlist", self.client.get(f"/events/{ev.pk}").content.decode())
        self.login("u_jordan")
        self.client.post(f"/events/{ev.pk}/rsvp", {"style": "cta", "uid": "m"}, **AJAX)  # cancel
        self.assertTrue(svc.is_going(mateo, ev))
        self.assertTrue(Notification.objects.filter(user=mateo, text__startswith="A spot opened up").exists())

    def test_host_gets_rsvp_notification(self):
        self.login("u_mateo")
        self.client.post("/events/e_pancakes/rsvp", {"style": "card", "uid": "m"}, **AJAX)
        n = Notification.objects.filter(user=self.jordan, kind="rsvp_to_your_event").first()
        self.assertIsNotNone(n)
        self.assertEqual(n.text, "Mateo J. is going to Study break: pancakes")

    # ---------------------------------------------------------------- /events/new

    def test_new_event_form(self):
        html = self.client.get("/events/new").content.decode()
        for s in (svc.tonight_label(), "Tomorrow 7pm", "This Saturday 9am", "Pick a date and time…",
                  "Other location…", "O’Neill Library lobby", "Jordan (you)", "BC Running Club",
                  "Invite-only event", "Only people you invite can see this and RSVP", "Invite people",
                  "Required: title, date and time, location, description. Posting as BC Running Club? Switch the host under your name.",
                  "Publish event", "Discard this event?", "Keep editing", 'data-preview="m-flyer-box"',
                  'data-bind="visibility"', "Mateo J. ’29"):
            self.assertIn(s, html)
        self.assertNotIn('class="tabbar"', html)
        self.assertIn("data-publish>Publish event<", html)
        html = self.client.get("/events/new?host=c_run").content.decode()
        self.assertIn("data-publish>Publish and invite my club<", html)
        html = self.client.get("/events/new?host=c_music").content.decode()
        self.assertIn("data-publish>Publish event<", html)

    def test_new_event_validation_keeps_values(self):
        r = self.client.post("/events/new", {"title": "", "type": "Sports", "when": "custom", "start": "",
                                             "where": "other", "where_other": "", "description": "",
                                             "price": "abc", "capacity": "-2", "visibility": "invite"})
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        for s in ("Add a title.", "Pick a date and time.", "Pick a location.", "Add a short description.",
                  "Enter a price like 5 or leave it blank for Free.", "Enter a whole number, or leave it blank for no limit."):
            self.assertIn(s, html)
        self.assertIn('aria-invalid="true"', html)
        self.assertIn('value="abc"', html)
        self.assertIn('<input type="hidden" name="visibility" value="invite">', html)
        self.assertIn('class="chip on" data-value="Sports"', html)
        self.assertIn('<option value="custom" selected>', html)
        self.assertEqual(Event.objects.filter(title="").count(), 0)
        r = self.new_event(when="custom", start="2020-01-01T10:00")
        self.assertIn("Pick a time in the future.", r.content.decode())

    def test_new_event_success(self):
        before = Event.objects.count()
        r = self.new_event(price="5", capacity="20")
        self.assertEqual(Event.objects.count(), before + 1)
        ev = Event.objects.latest("created_at")
        self.assertRedirects(r, f"/events/{ev.pk}", fetch_redirect_response=False)
        self.assertEqual(ev.host_user, self.jordan)
        self.assertEqual(ev.capacity, 20)
        self.assertEqual(ev.area, "Middle")
        msgs = [str(m) for m in r.wsgi_request._messages]
        self.assertIn("Event published", msgs)
        html = self.client.get(f"/events/{ev.pk}").content.decode()
        self.assertIn("$5 · 20 spots left", html)
        self.assertIn("Manage RSVPs", html)

    def test_new_event_club_host_notifies_members(self):
        self.new_event(host="c_run", title="Hill repeats", where="other", where_other="Heartbreak Hill")
        ev = Event.objects.get(title="Hill repeats")
        self.assertEqual(ev.host_club_id, "c_run")
        self.assertEqual(ev.place, "Heartbreak Hill")
        self.assertTrue(Notification.objects.filter(user_id="u_mateo", kind="club_update", text__contains="Hill repeats").exists())
        r = self.new_event(host="c_music", title="Not mine")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Event.objects.filter(title="Not mine").exists())

    def test_invite_only_visibility(self):
        self.new_event(title="Secret supper", visibility="invite", invite_user=["u_mateo"])
        ev = Event.objects.get(title="Secret supper")
        self.assertEqual(ev.visibility, "invite")
        self.login("u_dana")
        r = self.client.get(f"/events/{ev.pk}")
        self.assertEqual(r.status_code, 404)
        self.assertIn("This event isn’t available.", r.content.decode())
        page = self.client.get("/events/all/page?f=1&type=Academic&page=1&uid=m", **AJAX).json()
        self.assertNotIn("Secret supper", page["html"])
        self.assertNotIn(ev, svc.visible_events(User.objects.get(pk="u_dana")))
        self.login("u_mateo")
        self.assertEqual(self.client.get(f"/events/{ev.pk}").status_code, 200)
        page = self.client.get("/events/all/page?f=1&when=&type=Academic&page=1&uid=m", **AJAX).json()
        self.assertIn("Secret supper", page["html"])
