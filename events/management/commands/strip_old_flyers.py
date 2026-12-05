"""Delete the flyer images of events that ended more than 30 days ago
(events.services.PAST_WINDOW). The events, RSVPs and waitlist entries are kept for analytics.

The server also does this on its own about once an hour (events.middleware), so scheduling this
is optional. Use the same DEMO_CLOCK setting as the server.
"""

from django.core.management.base import BaseCommand

from events.services import strip_expired_flyers


class Command(BaseCommand):
    help = "Delete the flyers of events that ended more than 30 days ago (the events are kept)."

    def handle(self, *args, **options):
        count = strip_expired_flyers()
        self.stdout.write(self.style.SUCCESS(f"Removed {count} old flyer{'' if count == 1 else 's'}."))
