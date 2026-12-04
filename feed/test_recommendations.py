from accounts.models import Connection
from clubs.models import Club, JoinRequest, Membership
from events.models import RSVP, WaitlistEntry
from events.tests import EventTestBase, later, make


class RecommendationsTests(EventTestBase):
    def setUp(self):
        super().setUp()
        self.me.interests = ["Coding"]
        self.me.save(update_fields=["interests"])
        self.client.force_login(self.me)

    def page(self, **filters):
        return self.client.get("/events/discover", {"tab": "for_you", **filters})

    def test_events_rank_exact_then_related_and_skip_ineligible_events(self):
        related = make(self.host, interest_tags=["Robotics"], start=later(1))
        exact_later = make(self.host, start=later(3))
        exact_sooner = make(self.host, start=later(2))
        make(self.host, interest_tags=["Music"])
        make(self.host, start=later(-1))
        make(self.stranger, visibility="connections")
        make(self.me)
        going = make(self.host)
        waiting = make(self.host)
        RSVP.objects.create(event=going, user=self.me)
        WaitlistEntry.objects.create(event=waiting, user=self.me)
        self.me.blocked.add(self.friend)
        make(self.friend)

        response = self.page()
        self.assertEqual([card.event for card in response.context["cards"]], [exact_sooner, exact_later, related])
        self.assertContains(response, f'href="/events/{exact_sooner.pk}"')

    def test_events_fall_back_to_soonest_when_no_tags_match(self):
        later_event = make(self.host, interest_tags=["Music"], start=later(3))
        sooner_event = make(self.host, interest_tags=["Dance"], start=later(1))

        self.assertEqual([card.event for card in self.page().context["cards"]], [sooner_event, later_event])

    def test_clubs_prioritize_matching_categories_then_popularity(self):
        matching = Club.objects.create(name="Code Club", category="Tech & science")
        popular = Club.objects.create(name="Music Club", category="Arts & creativity")
        other = Club.objects.create(name="Art Club", category="Arts & creativity")
        joined = Club.objects.create(name="Joined Club", category="Tech & science")
        requested = Club.objects.create(name="Requested Club", category="Tech & science")
        Membership.objects.create(club=popular, user=self.friend)
        Membership.objects.create(club=joined, user=self.me)
        JoinRequest.objects.create(club=requested, user=self.me)

        response = self.page()
        self.assertEqual(response.context["recommended_clubs"], [matching, popular, other])
        self.assertContains(response, f'href="/clubs/{matching.pk}"')

    def test_all_tab_shows_popular_clubs_by_members_events_and_rsvps(self):
        members = Club.objects.create(name="Members Club", category="Tech & science")
        busy = Club.objects.create(name="Busy Club", category="Arts & creativity")
        quiet = Club.objects.create(name="Quiet Club", category="Arts & creativity")
        joined = Club.objects.create(name="Joined Club", category="Tech & science")
        for user in (self.host, self.friend):
            Membership.objects.create(club=members, user=user)
        event = make(self.host, host_club_id=busy.pk)  # 1 event + 2 RSVPs = 3 beats 2 members
        for user in (self.friend, self.stranger):
            RSVP.objects.create(event=event, user=user)
        for user in (self.host, self.friend, self.stranger):
            Membership.objects.create(club=joined, user=user)
        Membership.objects.create(club=joined, user=self.me)

        response = self.client.get("/events/discover")
        self.assertEqual(response.context["popular_clubs"], [busy, members, quiet])
        self.assertContains(response, "Popular clubs")
        self.assertEqual(self.client.get("/events/discover", {"past": "1"}).context["popular_clubs"], [])

    def test_people_reuse_connection_and_interest_privacy_rules(self):
        self.host.privacy_bio_interests = "connections"
        self.host.major = ""
        self.host.class_year = 2027
        self.host.save(update_fields=["privacy_bio_interests", "major", "class_year"])
        Connection.objects.create(from_user=self.me, to_user=self.stranger, status=Connection.PENDING)

        response = self.page()
        self.assertEqual([suggestion.user for suggestion in response.context["suggested_people"]], [self.friend])
        self.assertContains(response, f'href="/u/{self.friend.pk}"')
        self.assertNotContains(response, f'href="/u/{self.host.pk}"')
        self.assertContains(response, f'action="/people/{self.friend.pk}/connect"')
        result = self.client.post(f"/people/{self.friend.pk}/connect", HTTP_X_REQUESTED_WITH="fetch")
        self.assertTrue(result.json()["ok"])
        self.assertEqual(self.page().context["suggested_people"], [])

    def test_search_and_past_keep_the_existing_event_feed(self):
        exact = make(self.host, title="Coding workshop")
        make(self.host, title="Robotics workshop", interest_tags=["Robotics"])
        past = make(self.host, title="Earlier coding workshop", start=later(-1))

        filtered = self.page(q="workshop")
        self.assertEqual([card.event for card in filtered.context["cards"]], [exact])
        self.assertNotContains(filtered, "Recommended clubs")
        self.assertEqual([card.event for card in self.page(past="1").context["cards"]], [past])
