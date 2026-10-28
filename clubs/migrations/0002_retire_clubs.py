"""Drop retired club data after conversations/posts/notifications are safe."""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("clubs", "0001_initial"),
        ("messaging", "0003_preserve_retired_conversations"),
        ("accounts", "0006_retire_feature_preferences"),
        ("events", "0002_retire_events"),
    ]
    operations = [migrations.DeleteModel(name=name) for name in (
        "ClubFile", "ClubAlert", "JoinRequest", "Membership", "Club",
    )]
