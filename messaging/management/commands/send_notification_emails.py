"""Scheduled notification email work (spec §8). Run it every few minutes, e.g. with cron:

    */5 * * * *  cd /path/to/Turma && DEMO_CLOCK=off .venv/bin/python manage.py send_notification_emails

Each run:
  1. retries notification emails that are pending, failed (up to 5 attempts) or were abandoned
     mid-send, so a mail-server outage doesn't lose connection-request emails;
  2. emails students about messages still unread after 10 minutes, grouped by sender.
Overlapping runs are safe: every email and every chat is claimed atomically before sending.
Use the same DEMO_CLOCK setting as the server.
"""

from django.conf import settings
from django.core.management.base import BaseCommand

from accounts.services import retry_pending_emails
from messaging.services import send_unread_message_emails


class Command(BaseCommand):
    help = "Retry failed notification emails, then email students about messages unread for 10+ minutes."

    def handle(self, *args, **options):
        if settings.DEMO_CLOCK:
            self.stderr.write(
                "Note: the demo clock is on, so this command's clock restarts at the demo start time "
                "and won't match a running server. Set DEMO_CLOCK=off for both when scheduling it."
            )
        retried, failing = retry_pending_emails()
        queued = send_unread_message_emails()
        self.stdout.write(
            f"Retried {retried} email{'s' if retried != 1 else ''}; "
            f"queued {queued} message email{'s' if queued != 1 else ''}."
        )
        if failing:
            self.stderr.write(f"{failing} email{'s' if failing != 1 else ''} still failing; see EmailLog in the admin.")
