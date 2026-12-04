"""Club rules (clubs.services): roles, joining, officer tools, announcements, account deletion."""

from django.test import TestCase

from accounts.models import User
from accounts.services import ServiceError, delete_user_account

from . import services as svc
from .models import Club, JoinRequest, Membership


def student(key: str, name: str) -> User:
    return User.objects.create_user(
        username=f"{key}@bc.edu", email=f"{key}@bc.edu", name=name, initials=name[0],
        class_year="2028", major="Computer Science", interests=["Coding", "Music", "Art"],
        onboarding_complete=True,
    )


class ClubBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ava = student("ava", "Ava R.")      # president
        cls.maya = student("maya", "Maya A.")  # officer
        cls.sam = student("sam", "Sam K.")     # member
        cls.riley = student("riley", "Riley T.")  # not in the club
        cls.club = svc.create_club(
            cls.ava, name="Heights Film Society", category="Arts & creativity",
            description="One film a week, one short film a semester.", meets="Thu 7pm, Devlin 008",
        )
        svc.join(cls.maya, cls.club)
        svc.set_role(cls.ava, cls.club, cls.maya, "officer", "Secretary")
        svc.join(cls.sam, cls.club)

    def refuses(self, fn, *args, contains: str = ""):
        with self.assertRaises(ServiceError) as e:
            fn(*args)
        if contains:
            self.assertIn(contains, str(e.exception))


class CreateAndEditTests(ClubBase):
    def test_deleting_clubs_in_bulk_removes_hosted_events(self):
        from events.models import Event
        from events.tests import make

        event = make(self.ava, host_club_id=self.club.pk)
        Club.objects.filter(pk=self.club.pk).delete()
        self.assertFalse(Event.objects.filter(pk=event.pk).exists())

    def test_creator_becomes_president(self):
        self.assertEqual(svc.role_of(self.ava, self.club), "president")
        self.assertEqual(self.club.initials, "HFS")
        self.assertEqual(self.club.created_by, self.ava)

    def test_names_are_unique_ignoring_case_and_spaces(self):
        with self.assertRaises(ServiceError) as e:
            svc.create_club(self.riley, name="  heights   film society ", category="Arts & creativity", description="x")
        self.assertIn("already exists", str(e.exception))

    def test_required_fields(self):
        base = {"name": "Chess", "category": "Games & fandom", "description": "Weekly games."}
        for field, msg in (("name", "name"), ("category", "category"), ("description", "description")):
            with self.subTest(field=field), self.assertRaises(ServiceError) as e:
                svc.create_club(self.riley, **(base | {field: ""}))
            self.assertIn(msg, str(e.exception).lower())
        club = svc.create_club(self.riley, **base)
        self.assertEqual(club.initials, "CH")

    def test_only_officers_edit(self):
        fields = {"name": "Heights Film Club", "category": "Arts & creativity", "description": "Films."}
        self.refuses(svc.update_club, self.sam, self.club, contains="officers")
        svc.update_club(self.maya, self.club, **fields)
        self.club.refresh_from_db()
        self.assertEqual((self.club.name, self.club.initials), ("Heights Film Club", "HFC"))

    def test_only_president_deletes(self):
        self.refuses(svc.delete_club, self.maya, self.club, contains="president")
        svc.delete_club(self.ava, self.club)
        self.assertFalse(Club.objects.exists())
        self.assertFalse(Membership.objects.exists())

    def test_directory_search_and_category(self):
        svc.create_club(self.riley, name="Chess Club", category="Games & fandom", description="Weekly games.")
        self.assertEqual([c.name for c in svc.directory(q="film")], ["Heights Film Society"])
        self.assertEqual([c.name for c in svc.directory(q="weekly")], ["Chess Club"])
        self.assertEqual([c.name for c in svc.directory(category="Games & fandom")], ["Chess Club"])
        self.assertEqual(svc.directory().get(pk=self.club.pk).member_count, 3)


class JoinAndLeaveTests(ClubBase):
    def test_open_club_joins_right_away(self):
        self.assertEqual(svc.join(self.riley, self.club), "joined")
        self.assertTrue(svc.is_member(self.riley, self.club))
        self.refuses(svc.join, self.riley, self.club, contains="already")

    def test_approval_club_makes_a_request(self):
        self.club.privacy = Club.REQUEST
        self.club.save()
        self.assertEqual(svc.join(self.riley, self.club), "requested")
        self.assertFalse(svc.is_member(self.riley, self.club))
        self.refuses(svc.join, self.riley, self.club, contains="waiting")
        svc.cancel_request(self.riley, self.club)
        self.assertFalse(JoinRequest.objects.exists())

    def test_officers_approve_and_decline(self):
        self.club.privacy = Club.REQUEST
        self.club.save()
        svc.join(self.riley, self.club)
        req = self.club.join_requests.get()
        self.refuses(svc.approve_request, self.sam, self.club, req.pk, contains="officers")
        svc.approve_request(self.maya, self.club, req.pk)
        self.assertEqual(svc.role_of(self.riley, self.club), "member")
        self.refuses(svc.approve_request, self.maya, self.club, req.pk, contains="anymore")

        other = student("lee", "Lee P.")
        svc.join(other, self.club)
        svc.decline_request(self.ava, self.club, self.club.join_requests.get().pk)
        self.assertFalse(svc.is_member(other, self.club))

    def test_opening_a_club_lets_waiting_students_in(self):
        self.club.privacy = Club.REQUEST
        self.club.save()
        svc.join(self.riley, self.club)
        svc.update_club(self.ava, self.club, name=self.club.name, category=self.club.category,
                        description=self.club.description, privacy=Club.OPEN)
        self.assertTrue(svc.is_member(self.riley, self.club))
        self.assertFalse(JoinRequest.objects.exists())

    def test_members_leave_but_president_hands_off_first(self):
        svc.leave(self.sam, self.club)
        self.assertFalse(svc.is_member(self.sam, self.club))
        self.refuses(svc.leave, self.ava, self.club, contains="president")
        self.refuses(svc.leave, self.riley, self.club, contains="not a member")


class OfficerToolTests(ClubBase):
    def test_president_promotes_and_demotes(self):
        self.refuses(svc.set_role, self.maya, self.club, self.sam, "officer", contains="president")
        svc.set_role(self.ava, self.club, self.sam, "officer", "Treasurer")
        self.assertTrue(svc.is_officer(self.sam, self.club))
        self.assertEqual(svc.membership(self.sam, self.club).title, "Treasurer")
        svc.set_role(self.ava, self.club, self.sam, "member", "Treasurer")
        m = svc.membership(self.sam, self.club)
        self.assertEqual((m.role, m.title), ("member", ""))
        self.refuses(svc.set_role, self.ava, self.club, self.sam, "president")
        self.refuses(svc.set_role, self.ava, self.club, self.ava, "member", contains="presidency")

    def test_remove_rules(self):
        self.refuses(svc.remove_member, self.sam, self.club, self.riley, contains="officers")
        other_officer = student("lee", "Lee P.")
        svc.join(other_officer, self.club)
        svc.set_role(self.ava, self.club, other_officer, "officer")
        self.refuses(svc.remove_member, self.maya, self.club, other_officer, contains="Only the president")
        self.refuses(svc.remove_member, self.maya, self.club, self.ava, contains="can’t be removed")
        self.refuses(svc.remove_member, self.maya, self.club, self.maya, contains="Leave")
        self.refuses(svc.remove_member, self.maya, self.club, self.riley, contains="isn’t in this club")
        svc.remove_member(self.maya, self.club, self.sam)
        svc.remove_member(self.ava, self.club, other_officer)
        self.assertEqual({m.user for m in self.club.memberships.all()}, {self.ava, self.maya})

    def test_transfer_presidency(self):
        self.refuses(svc.transfer_presidency, self.ava, self.club, self.riley, contains="isn’t in this club")
        svc.transfer_presidency(self.ava, self.club, self.sam)
        self.assertEqual(svc.role_of(self.sam, self.club), "president")
        self.assertEqual(svc.role_of(self.ava, self.club), "officer")
        self.assertEqual(self.club.memberships.filter(role="president").count(), 1)
        svc.leave(self.ava, self.club)  # no longer president, so they can go

    def test_member_list_order_and_blocks(self):
        self.assertEqual([m.user for m in svc.members(self.riley, self.club)], [self.ava, self.maya, self.sam])
        self.sam.blocked.add(self.riley)
        self.assertEqual([m.user for m in svc.members(self.riley, self.club)], [self.ava, self.maya])


class AnnouncementTests(ClubBase):
    def test_only_officers_announce(self):
        self.refuses(svc.announce, self.sam, self.club, "Hi", contains="officers")
        self.refuses(svc.announce, self.maya, self.club, "   ", contains="Write")
        self.refuses(svc.announce, self.maya, self.club, "x" * 1001, contains="1000")
        a = svc.announce(self.maya, self.club, "  Screening Thursday  ")
        self.assertEqual(a.text, "Screening Thursday")
        self.refuses(svc.delete_announcement, self.sam, self.club, a.pk)
        svc.delete_announcement(self.ava, self.club, a.pk)
        self.assertFalse(self.club.announcements.exists())


class AccountDeletionTests(ClubBase):
    def test_club_events_keep_attendees_when_an_officer_or_president_is_deleted(self):
        from events import services as events
        from events.tests import make

        officer_event = make(self.maya, host_club_id=self.club.pk, capacity=1)
        president_event = make(self.ava, host_club_id=self.club.pk)
        events.rsvp(self.sam, officer_event)
        events.rsvp(self.riley, officer_event)

        delete_user_account(self.maya)
        officer_event.refresh_from_db()
        self.assertEqual(officer_event.created_by, self.ava)

        delete_user_account(self.ava)
        for event in (officer_event, president_event):
            event.refresh_from_db()
            self.assertEqual(event.created_by, self.sam)
            self.assertEqual(event.host_club_id, self.club.pk)
        self.assertTrue(events.is_going(self.sam, officer_event))
        self.assertEqual(events.waitlist_position(self.riley, officer_event), 1)

    def test_club_passes_to_officer_then_member_then_is_removed(self):
        delete_user_account(self.ava)
        self.assertEqual(svc.role_of(self.maya, self.club), "president")
        delete_user_account(self.maya)
        self.assertEqual(svc.role_of(self.sam, self.club), "president")
        delete_user_account(self.sam)
        self.assertFalse(Club.objects.exists())
