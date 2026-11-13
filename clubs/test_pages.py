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
