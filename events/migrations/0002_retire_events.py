"""Drop retired event data after retained posts have been detached."""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("events", "0001_initial"), ("feed", "0002_student_posts_only")]
    operations = [migrations.DeleteModel(name=name) for name in (
        "EventAlert", "EventComment", "RSVP", "WaitlistEntry", "Event",
    )]
