"""Club URLs through the test client: what each kind of student gets back and is allowed to post.

The page views return their context as JSON until the frontend adds the templates, so these tests
check data and permissions, not markup.
"""

from django.test import override_settings

from . import services as svc
from .tests import ClubBase

AJAX = {"HTTP_X_REQUESTED_WITH": "fetch"}


class PageBase(ClubBase):
    def url(self, suffix=""):
        return f"/clubs/{self.club.pk}{suffix}"

    def data(self, path, who, **params):
        self.client.force_login(who)
        r = self.client.get(path, params)
        self.assertEqual(r.status_code, 200)
        return r.json()

    def post(self, path, who, **fields):
        self.client.force_login(who)
        return self.client.post(path, fields, **AJAX)


class DirectoryTests(PageBase):
    def setUp(self):
        svc.create_club(self.sam, name="Chess Club", category="Games & fandom", description="Weekly games.")

    def names(self, d):
        return [r["name"] for r in d["rows"]]

    def test_lists_clubs_with_my_state(self):
        d = self.data("/clubs", self.maya)
        self.assertEqual(d["template"], "clubs/directory.html")
        self.assertEqual(self.names(d), ["Chess Club", "Heights Film Society"])
        film = d["rows"][1]
        self.assertEqual((film["member_count"], film["my_role"], film["requested"]), (3, "officer", False))
        self.assertEqual(d["rows"][0]["my_role"], None)
        self.assertEqual([r["name"] for r in d["mine"]], ["Heights Film Society"])

    def test_search_category_and_mine(self):
        self.assertEqual(self.names(self.data("/clubs", self.riley, q="chess")), ["Chess Club"])
        self.assertEqual(self.names(self.data("/clubs", self.riley, q="weekly")), ["Chess Club"])
        self.assertEqual(self.names(self.data("/clubs", self.riley, category="Arts & creativity")),
                         ["Heights Film Society"])
        d = self.data("/clubs", self.riley, q="zzz")
        self.assertEqual((d["rows"], d["filtered"]), ([], True))
        self.assertEqual(self.data("/clubs", self.riley, tab="mine")["rows"], [])
        self.assertEqual(self.data("/clubs", self.riley, category="Not a category")["category"], "")

    def test_requested_shows_up(self):
        self.club.privacy = "request"
        self.club.save()
        svc.join(self.riley, self.club)
        row = next(r for r in self.data("/clubs", self.riley)["rows"] if r["id"] == self.club.pk)
        self.assertEqual((row["my_role"], row["requested"], row["needs_approval"]), (None, True, True))


class ClubPageTests(PageBase):
    def test_outsider_sees_leaders_but_not_members(self):
        d = self.data(self.url(), self.riley)
        self.assertEqual(d["club"]["meets"], "Thu 7pm, Devlin 008")
        self.assertEqual(d["club"]["member_count"], 3)
        self.assertEqual([(m["user"]["name"], m["role"], m["title"]) for m in d["leaders"]],
                         [("Ava R.", "president", ""), ("Maya A.", "officer", "Secretary")])
        self.assertEqual(d["people"], [])
        self.assertEqual((d["r"]["my_role"], d["me_officer"], d["waiting"]), (None, False, 0))

    def test_member_sees_everyone(self):
        d = self.data(self.url(), self.sam)
        self.assertEqual([m["user"]["name"] for m in d["people"]], ["Ava R.", "Maya A.", "Sam K."])
        self.assertEqual(d["r"]["my_role"], "member")

    def test_officer_sees_waiting_count_and_announcements(self):
        self.club.privacy = "request"
        self.club.save()
        svc.join(self.riley, self.club)
        svc.announce(self.maya, self.club, "Screening Thursday")
        d = self.data(self.url(), self.maya)
        self.assertEqual((d["me_officer"], d["waiting"]), (True, 1))
        self.assertEqual(d["announcements"][0]["text"], "Screening Thursday")
        self.assertEqual(d["announcements"][0]["author"]["name"], "Maya A.")
        self.assertEqual(self.data(self.url(), self.sam)["waiting"], 0)  # members don't get the count

    def test_unknown_club_is_404(self):
        self.client.force_login(self.riley)
        self.assertEqual(self.client.get("/clubs/c_nope").status_code, 404)

    def test_template_is_used_once_the_frontend_adds_it(self):
        with override_settings(TEMPLATES=[{
            "BACKEND": "django.template.backends.django.DjangoTemplates",
            "OPTIONS": {"loaders": [("django.template.loaders.locmem.Loader",
                                     {"clubs/detail.html": "{{ club.name }} · {{ r.role }}"})]},
        }]):
            self.client.force_login(self.sam)
            r = self.client.get(self.url())
            self.assertEqual(r.content.decode(), "Heights Film Society · member")
            self.assertEqual(self.client.get(self.url(), {"format": "json"})["Content-Type"], "application/json")


class JoinLeaveTests(PageBase):
    def test_join_and_leave(self):
        r = self.post(self.url("/join"), self.riley)
        self.assertEqual(r.json()["state"], "joined")
        self.assertTrue(svc.is_member(self.riley, self.club))
        self.assertEqual(self.post(self.url("/join"), self.riley).status_code, 400)
        r = self.post(self.url("/leave"), self.riley)
        self.assertEqual(r.json()["toast"], "You left Heights Film Society")
        self.assertFalse(svc.is_member(self.riley, self.club))

    def test_request_and_cancel(self):
        self.club.privacy = "request"
        self.club.save()
        self.assertEqual(self.post(self.url("/join"), self.riley).json()["state"], "requested")
        self.assertEqual(self.post(self.url("/cancel"), self.riley).status_code, 200)
        self.assertFalse(svc.has_requested(self.riley, self.club))
        self.assertEqual(self.post(self.url("/cancel"), self.riley).status_code, 400)

    def test_president_cannot_leave(self):
        r = self.post(self.url("/leave"), self.ava)
        self.assertEqual(r.status_code, 400)
        self.assertIn("president", r.json()["error"])

    def test_plain_form_posts_redirect(self):
        self.client.force_login(self.riley)
        r = self.client.post(self.url("/join"), HTTP_REFERER=self.url())
        self.assertRedirects(r, self.url(), fetch_redirect_response=False)

    def test_actions_need_post(self):
        self.client.force_login(self.riley)
        self.assertEqual(self.client.get(self.url("/join")).status_code, 405)


class CreateEditTests(PageBase):
    FIELDS = {"name": "Chess Club", "category": "Games & fandom", "description": "Weekly games.",
              "meets": "Tue 8pm", "privacy": "request"}

    def test_form_options(self):
        d = self.data("/clubs/new", self.riley)
        self.assertEqual(d["template"], "clubs/form.html")
        self.assertIn("Games & fandom", d["categories"])
        self.assertEqual(d["limits"], {"name": 60, "description": 600, "meets": 80})
        self.assertEqual(d["club"], None)

    def test_start_a_club(self):
        r = self.post("/clubs/new", self.riley, **self.FIELDS)
        club = svc.Club.objects.get(name="Chess Club")
        self.assertEqual(r.json()["redirect"], f"/clubs/{club.pk}")
        self.assertEqual(svc.role_of(self.riley, club), "president")
        self.assertTrue(club.needs_approval)

    def test_plain_form_redirects_to_the_club(self):
        self.client.force_login(self.riley)
        r = self.client.post("/clubs/new", self.FIELDS)
        self.assertRedirects(r, f"/clubs/{svc.Club.objects.get(name='Chess Club').pk}", fetch_redirect_response=False)

    def test_errors(self):
        r = self.post("/clubs/new", self.riley, **(self.FIELDS | {"name": "heights film society"}))
        self.assertEqual((r.status_code, r.json()["error"]), (400, "A club with that name already exists."))
        self.client.force_login(self.riley)
        r = self.client.post("/clubs/new", self.FIELDS | {"description": ""})  # plain form keeps the values
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["v"]["name"], "Chess Club")
        self.assertIn("description", r.json()["error"])

    def test_only_officers_edit(self):
        url = self.url("/edit")
        for who, code in ((self.riley, 404), (self.sam, 404), (self.maya, 200), (self.ava, 200)):
            with self.subTest(who=who.name):
                self.client.force_login(who)
                self.assertEqual(self.client.get(url).status_code, code)
        self.assertEqual(self.data(url, self.maya)["is_president"], False)
        self.assertEqual(self.data(url, self.ava)["v"]["meets"], "Thu 7pm, Devlin 008")
        r = self.post(url, self.maya, **(self.FIELDS | {"name": "Heights Film Society", "privacy": "open"}))
        self.assertEqual(r.status_code, 200)
        self.club.refresh_from_db()
        self.assertEqual(self.club.description, "Weekly games.")
        self.assertEqual(self.post(url, self.sam, **self.FIELDS).status_code, 404)

    def test_only_president_deletes(self):
        self.assertEqual(self.post(self.url("/delete"), self.maya).status_code, 400)
        r = self.post(self.url("/delete"), self.ava)
        self.assertEqual(r.json()["redirect"], "/clubs")
        self.assertFalse(svc.Club.objects.filter(pk=self.club.pk).exists())


class ManageTests(PageBase):
    def test_only_officers(self):
        for who, code in ((self.riley, 404), (self.sam, 404), (self.maya, 200), (self.ava, 200)):
            with self.subTest(who=who.name):
                self.client.force_login(who)
                self.assertEqual(self.client.get(self.url("/manage")).status_code, code)

    def test_requests_and_approve(self):
        self.club.privacy = "request"
        self.club.save()
        svc.join(self.riley, self.club)
        d = self.data(self.url("/manage"), self.maya)
        self.assertEqual(d["me_president"], False)
        req = d["requests"][0]
        self.assertEqual(req["user"]["name"], "Riley T.")
        r = self.post(self.url(f"/requests/{req['id']}/approve"), self.maya)
        self.assertEqual(r.json()["toast"], "Riley T. joined Heights Film Society")
        self.assertTrue(svc.is_member(self.riley, self.club))

    def test_decline(self):
        self.club.privacy = "request"
        self.club.save()
        svc.join(self.riley, self.club)
        rid = self.club.join_requests.get().pk
        self.assertEqual(self.post(self.url(f"/requests/{rid}/decline"), self.sam).status_code, 400)
        self.post(self.url(f"/requests/{rid}/decline"), self.ava)
        self.assertFalse(svc.has_requested(self.riley, self.club))
        self.assertFalse(svc.is_member(self.riley, self.club))

    def test_officer_limits(self):
        self.assertEqual(self.post(self.url(f"/members/{self.sam.pk}/role"), self.maya, role="officer").status_code, 400)
        self.assertEqual(self.post(self.url(f"/members/{self.ava.pk}/remove"), self.maya).status_code, 400)
        self.assertEqual(self.post(self.url(f"/members/{self.sam.pk}/remove"), self.maya).status_code, 200)
        self.assertFalse(svc.is_member(self.sam, self.club))

    def test_president_tools(self):
        self.assertTrue(self.data(self.url("/manage"), self.ava)["me_president"])
        r = self.post(self.url(f"/members/{self.sam.pk}/role"), self.ava, role="officer", title="Treasurer")
        self.assertEqual(r.json()["toast"], "Sam K. is the Treasurer")
        self.post(self.url(f"/members/{self.maya.pk}/remove"), self.ava)
        self.assertFalse(svc.is_member(self.maya, self.club))
        r = self.post(self.url(f"/members/{self.sam.pk}/president"), self.ava)
        self.assertEqual(r.json()["redirect"], self.url())
        self.assertEqual((svc.role_of(self.sam, self.club), svc.role_of(self.ava, self.club)), ("president", "officer"))

    def test_unknown_student_is_404(self):
        self.client.force_login(self.ava)
        self.assertEqual(self.client.post(self.url("/members/u_nope/remove")).status_code, 404)


class AnnouncementAndNotificationTests(PageBase):
    def test_officer_posts_and_members_are_notified(self):
        self.assertEqual(self.post(self.url("/announcements"), self.maya, text="Screening Thursday").status_code, 200)
        for who in (self.ava, self.sam):
            n = who.notifications.get()
            self.assertEqual((n.kind, n.text, n.href),
                             ("club_announcement", "New announcement in Heights Film Society", self.url()))
        self.assertFalse(self.maya.notifications.exists())  # not for your own post
        self.assertFalse(self.riley.notifications.exists())  # not a member

    def test_members_cannot_post_or_delete(self):
        a = svc.announce(self.maya, self.club, "Hello")
        self.assertEqual(self.post(self.url("/announcements"), self.sam, text="Hi").status_code, 400)
        self.assertEqual(self.post(self.url(f"/announcements/{a.pk}/delete"), self.sam).status_code, 400)
        self.assertEqual(self.post(self.url(f"/announcements/{a.pk}/delete"), self.ava).status_code, 200)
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
