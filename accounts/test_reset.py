"""Regression boundary for the retained product after retiring unfinished areas."""
from django.test import TestCase
from django.urls import Resolver404, resolve

from accounts.models import Connection, User
from accounts import services as accounts
from feed.models import Post
from messaging.models import Message, Thread


class ResetTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def student(key, name):
            return User.objects.create_user(username=f'{key}@bc.edu', email=f'{key}@bc.edu',
                name=name, initials=name[0], class_year='2029', major='Computer Science',
                interests=['Coding', 'AI', 'Music'], onboarding_complete=True)
        cls.me = student('me', 'Test Student')
        cls.friend = student('friend', 'Friend Student')
        cls.stranger = student('stranger', 'Other Student')
        Connection.objects.create(from_user=cls.me, to_user=cls.friend, status='accepted')
        cls.post = Post.objects.create(author_user=cls.friend, body='A student update', interest_tags=['Coding'])

    def setUp(self):
        self.client.force_login(self.me)

    def test_retired_routes_do_not_resolve(self):
        for path in ('/events', '/events/new', '/clubs', '/clubs/new', '/market', '/market/new',
                     '/calendar', '/search', '/onboarding/clubs'):
            with self.subTest(path=path), self.assertRaises(Resolver404):
                resolve(path)

    def test_supported_pages_render_without_retired_navigation(self):
        for path in ('/', '/profile', '/profile/edit', '/settings', '/settings/privacy',
                     '/settings/verification', '/settings/blocked', '/settings/safety',
                     '/messages', '/connections', f'/u/{self.friend.pk}'):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                html = response.content.decode()
                for prefix in ('/events', '/market', '/clubs', '/calendar', '/search'):
                    self.assertNotIn(f'href="{prefix}', html)
                    self.assertNotIn(f'action="{prefix}', html)

    def test_home_keeps_student_posts_and_full_program_name(self):
        response = self.client.get('/')
        self.assertContains(response, 'A student update')
        self.assertContains(response, 'Computer Science')
        self.assertNotContains(response, 'Happening tonight')
        self.assertNotContains(response, 'Market near you')

    def test_post_creation_keeps_links_and_interest_tags(self):
        response = self.client.post('/post/new', {'body': 'Study together', 'link': 'bc.edu', 'tags': ['Coding']})
        self.assertEqual(response.status_code, 302)
        post = Post.objects.get(body='Study together')
        self.assertEqual(post.author_user, self.me)
        self.assertEqual(post.link, 'https://bc.edu')
        self.assertEqual(post.interest_tags, ['Coding'])

    def test_likes_and_comments_still_work(self):
        headers = {'HTTP_X_REQUESTED_WITH': 'fetch'}
        self.assertEqual(self.client.post(f'/posts/{self.post.pk}/like', **headers).status_code, 200)
        self.assertTrue(self.post.liked_by.filter(pk=self.me.pk).exists())
        self.assertEqual(self.client.post(f'/posts/{self.post.pk}/comment', {'text': 'Count me in'}, **headers).status_code, 200)
        self.assertTrue(self.post.comments.filter(author=self.me, text='Count me in').exists())

    def test_interest_filter_survives_without_event_filters(self):
        self.client.get('/?f=1&interest=Music')
        response = self.client.get('/')
        self.assertNotContains(response, 'A student update')
        self.client.get('/?f=1&interest=Coding')
        self.assertContains(self.client.get('/'), 'A student update')

    def test_interests_continue_directly_to_people(self):
        self.me.onboarding_complete = False
        self.me.save()
        response = self.client.post('/onboarding/interests', {'interests': ['Coding', 'AI', 'Music']})
        self.assertRedirects(response, '/onboarding/people', fetch_redirect_response=False)
        self.assertContains(self.client.get('/onboarding/people'), 'Step 4 of 4')

    def test_profile_edit_preserves_devan_fields(self):
        response = self.client.post('/profile/edit', {'name': 'Ignore this', 'class_year': '2029',
            'major': 'Computer Science', 'minor': 'Data Science', 'bio': 'Hello BC',
            'interests': ['Coding', 'AI', 'Music'], 'privacy_bio_interests': 'connections',
            'privacy_major_minor': 'everyone'})
        self.assertEqual(response.status_code, 302)
        self.me.refresh_from_db()
        self.assertEqual(self.me.name, 'Test Student')
        self.assertEqual(self.me.bio, 'Hello BC')
        self.assertEqual(self.me.minor, 'Data Science')
        self.assertEqual(self.me.privacy_bio_interests, 'connections')

    def test_private_bio_is_hidden_from_nonconnection(self):
        self.stranger.bio = 'Private bio'
        self.stranger.privacy_bio_interests = 'connections'
        self.stranger.save()
        self.assertNotContains(self.client.get(f'/u/{self.stranger.pk}'), 'Private bio')

    def test_direct_messages_send_and_mark_read(self):
        thread = Thread.objects.create(kind='dm')
        thread.participants.add(self.me, self.friend)
        response = self.client.post(f'/messages/{thread.pk}/send', {'text': 'Hello'})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(thread.messages.filter(sender=self.me, text='Hello').exists())
        self.assertEqual(self.client.get(f'/messages/{thread.pk}').status_code, 200)
        self.assertTrue(thread.states.filter(user=self.me, last_read_at__isnull=False).exists())

    def test_nonparticipant_cannot_read_messages(self):
        thread = Thread.objects.create(kind='group', name='Private group', created_by=self.friend)
        thread.participants.add(self.friend, self.stranger)
        Message.objects.create(thread=thread, sender=self.friend, text='Private message')
        self.assertEqual(self.client.get(f'/messages/{thread.pk}').status_code, 404)

    def test_account_deletion_preserves_jack_group_ownership_rule(self):
        owned = Thread.objects.create(kind='group', name='Owned', created_by=self.me)
        owned.participants.add(self.me, self.friend, self.stranger)
        other = Thread.objects.create(kind='group', name='Others', created_by=self.friend)
        other.participants.add(self.me, self.friend, self.stranger)
        accounts.delete_user_account(self.me)
        self.assertFalse(Thread.objects.filter(pk=owned.pk).exists())
        self.assertTrue(Thread.objects.filter(pk=other.pk).exists())
        self.assertEqual(other.participants.count(), 2)
