"""Throttled message emails (spec §8). Schedule it every few minutes, e.g. with cron:

    */5 * * * *  cd /path/to/Turma && .venv/bin/python manage.py send_message_emails

Each run emails students who chose Email or Both for messages, about messages still unread after
10 minutes, grouped by sender. Running it more often never sends a message twice.
"""

from django.conf import settings
from django.core.management.base import BaseCommand

from messaging.services import send_unread_message_emails


class Command(BaseCommand):
    help = "Email students about direct/group messages still unread after 10 minutes."

    def handle(self, *args, **options):
        if settings.DEMO_CLOCK:
            self.stderr.write(
                "Note: the demo clock is on, so this command's clock restarts at the demo start time "
                "and won't match a running server. Set DEMO_CLOCK=off when scheduling it for real."
            )
        sent = send_unread_message_emails()
        self.stdout.write(f"Sent {sent} message email{'s' if sent != 1 else ''}.")
