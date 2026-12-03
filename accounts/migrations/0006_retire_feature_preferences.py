"""Keep retained conversation notifications before removing club relationships.

Removed preferences and discarded notifications require a pre-reset backup for
full rollback; reversing schema alone recreates fields with their defaults.
"""
from django.db import migrations, models


def preserve_notifications(apps, schema_editor):
    Notification = apps.get_model("accounts", "Notification")
    notices = Notification.objects.using(schema_editor.connection.alias)
    notices.exclude(kind__in=["connection_request", "connection_accepted", "message", "market_inquiry"]).delete()
    notices.filter(kind="market_inquiry", thread__isnull=True).delete()
    notices.filter(kind="market_inquiry").update(kind="message", meta="Message")
    for notice in notices.filter(kind="message", thread__isnull=False).iterator():
        notices.filter(pk=notice.pk).update(href=f"/messages/{notice.thread_id}")
    for prefix in ("/market", "/events", "/clubs", "/calendar", "/search"):
        notices.filter(href__startswith=prefix).delete()

    # Flush deferred foreign-key checks before this migration alters Notification.
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("SET CONSTRAINTS ALL IMMEDIATE")


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0005_update_majors_and_minors"),
        ("messaging", "0003_preserve_retired_conversations"),
    ]
    operations = [
        migrations.RunPython(preserve_notifications, migrations.RunPython.noop),
        migrations.RemoveField(model_name="notification", name="club"),
        migrations.AlterField(model_name="notification", name="kind", field=models.CharField(choices=[("connection_request", "Connections"), ("connection_accepted", "Connections"), ("message", "Message")], max_length=24)),
        *[migrations.RemoveField(model_name="user", name=name) for name in (
            "events_attended", "sales", "rating", "move_out_mode", "pref_rsvps",
            "pref_event_reminders", "pref_clubs", "pref_market",
        )],
    ]
