"""Delete events that ended more than 30 days ago (events.services.PAST_WINDOW), with their
flyers, RSVPs and waitlist entries.

The server also does this on its own about once an hour (events.middleware), so scheduling this
is optional. Use the same DEMO_CLOCK setting as the server.
"""

from django.core.management.base import BaseCommand

from events.services import purge_expired


class Command(BaseCommand):
    help = "Delete events that ended more than 30 days ago."

    def handle(self, *args, **options):
        count = purge_expired()
        self.stdout.write(self.style.SUCCESS(f"Deleted {count} past event{'' if count == 1 else 's'}."))
