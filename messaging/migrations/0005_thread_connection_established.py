"""Preserve existing DM history while gating newly unestablished conversations."""

from django.db import migrations, models


def preserve_existing_dms(apps, schema_editor):
    Thread = apps.get_model("messaging", "Thread")
    # Existing DMs were created by the connections-only dm_with service. This also
    # retains history for students who removed their connection before the upgrade.
    Thread.objects.using(schema_editor.connection.alias).filter(kind="dm").update(connection_established=True)


class Migration(migrations.Migration):
    dependencies = [("messaging", "0004_threadstate_last_emailed_at")]

    operations = [
        migrations.AddField(
            model_name="thread", name="connection_established",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(preserve_existing_dms, migrations.RunPython.noop),
    ]
