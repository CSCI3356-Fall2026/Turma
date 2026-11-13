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

    def test_president_cannot_leave_through_the_page(self):
        self.client.force_login(self.ava)
        r = self.client.post(self.url("/leave"), HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 400)
        self.assertIn("president", r.json()["error"])

    def test_actions_need_post(self):
        self.client.force_login(self.riley)
        self.assertEqual(self.client.get(self.url("/join")).status_code, 405)
