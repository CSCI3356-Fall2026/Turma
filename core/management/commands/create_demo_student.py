"""Create one persistent local student for demonstrating connection requests and messaging."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User


DEMO_ID = "u_demo_student"
DEMO_EMAIL = "demo.student@bc.edu"


class Command(BaseCommand):
    help = "Create the local Demo Student profile (safe to run more than once)."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("The demo student is available only when DEBUG is enabled.")

        user = User.objects.filter(pk=DEMO_ID).first()
        if user is None:
            if User.objects.filter(username=DEMO_EMAIL).exists() or User.objects.filter(email=DEMO_EMAIL).exists():
                raise CommandError(f"{DEMO_EMAIL} is already used by another account.")
            user = User(
                id=DEMO_ID, username=DEMO_EMAIL, email=DEMO_EMAIL,
                name="Demo Student", initials="DS", class_year="2029",
                major="Computer Science", interests=["Coding", "AI", "Running"],
                bio="A local demo student. Connection requests accept automatically.",
                onboarding_complete=True, is_demo=True,
                notify_connection_requests="in_app", notify_messages="in_app",
            )
            user.set_unusable_password()
            user.save()
        elif not user.is_demo or user.email.lower() != DEMO_EMAIL:
            raise CommandError(f"{DEMO_ID} is already used by a non-demo account.")

        self.stdout.write(self.style.SUCCESS(
            f"{user.name} is ready. Find the labeled profile in Connections → Sent → People you may know."
        ))
