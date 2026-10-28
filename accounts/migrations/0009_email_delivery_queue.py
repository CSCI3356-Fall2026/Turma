"""EmailLog becomes a delivery queue: pending → sending → sent / failed, with retries (spec §8).

Rows that existed before were only written after a successful send, so they are marked sent.
"""
from django.db import migrations, models

STATUS = [("pending", "Pending"), ("sending", "Sending"), ("sent", "Sent"), ("failed", "Failed")]


def mark_existing_sent(apps, schema_editor):
    EmailLog = apps.get_model("accounts", "EmailLog")
    rows = EmailLog.objects.using(schema_editor.connection.alias)
    for row in rows.iterator():
        rows.filter(pk=row.pk).update(status="sent", attempts=1, sent_at=row.created_at)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0008_sanitize_message_notifications")]

    operations = [
        migrations.AddField("emaillog", "body", models.TextField(blank=True, default="")),
        migrations.AddField("emaillog", "status", models.CharField(choices=STATUS, default="pending", max_length=8)),
        migrations.AddField("emaillog", "attempts", models.PositiveSmallIntegerField(default=0)),
        migrations.AddField("emaillog", "last_error", models.CharField(blank=True, default="", max_length=300)),
        migrations.AddField("emaillog", "claimed_at", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("emaillog", "sent_at", models.DateTimeField(blank=True, null=True)),
        migrations.RunPython(mark_existing_sent, migrations.RunPython.noop),
        migrations.AddIndex("emaillog", models.Index(fields=["status", "created_at"], name="emaillog_status_idx")),
    ]
