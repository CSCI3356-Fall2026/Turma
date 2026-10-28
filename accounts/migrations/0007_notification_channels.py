"""Notification preferences become a per-type delivery channel: In-app, Email or Both (spec §8).

Old settings were an Off/Instant switch per type plus one global email switch. They carry over as:
  type on + email on  → Both
  type on + email off → In-app
  type off            → In-app (the bell can't be turned off, so this is the quietest choice)
Reversing restores the switches from the channels (Email or Both turns the email switch back on).
"""
from django.db import migrations, models

CHANNELS = [("in_app", "In-app"), ("email", "Email"), ("both", "Both")]
TYPES = [("pref_connection_requests", "notify_connection_requests"), ("pref_messages", "notify_messages")]


def forwards(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    for user in User.objects.using(schema_editor.connection.alias).iterator():
        for old, new in TYPES:
            on = getattr(user, old)
            setattr(user, new, "both" if on and user.pref_email else "in_app")
        user.save(update_fields=[new for _, new in TYPES])


def backwards(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    for user in User.objects.using(schema_editor.connection.alias).iterator():
        channels = [getattr(user, new) for _, new in TYPES]
        for old, _ in TYPES:
            setattr(user, old, True)
        user.pref_email = any(c in ("email", "both") for c in channels)
        user.save(update_fields=[old for old, _ in TYPES] + ["pref_email"])


class Migration(migrations.Migration):
    dependencies = [("accounts", "0006_retire_feature_preferences")]

    operations = [
        migrations.AddField(
            model_name="user", name="notify_connection_requests",
            field=models.CharField(choices=CHANNELS, default="both", max_length=6),
        ),
        migrations.AddField(
            model_name="user", name="notify_messages",
            field=models.CharField(choices=CHANNELS, default="in_app", max_length=6),
        ),
        migrations.RunPython(forwards, backwards),
        migrations.RemoveField(model_name="user", name="pref_connection_requests"),
        migrations.RemoveField(model_name="user", name="pref_messages"),
        migrations.RemoveField(model_name="user", name="pref_email"),
    ]
