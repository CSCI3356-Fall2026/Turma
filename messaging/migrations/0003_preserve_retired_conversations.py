"""Detach retained conversations before any retired feature tables are dropped.

Schema rollback can restore the removed columns, but cannot reconstruct their old
values or original thread kinds. Restore a pre-reset backup for a full rollback.
"""
from django.db import migrations, models


def preserve_conversations(apps, schema_editor):
    alias = schema_editor.connection.alias
    Thread = apps.get_model("messaging", "Thread")
    Membership = apps.get_model("clubs", "Membership")
    participants = Thread.participants.through
    # Club group chats used memberships dynamically. Inquiry chats already have
    # explicit participants and must not gain every member of their former club.
    for thread in Thread.objects.using(alias).filter(kind="club", inquiry=False).iterator():
        user_ids = Membership.objects.using(alias).filter(club_id=thread.club_id).values_list("user_id", flat=True)
        participants.objects.using(alias).bulk_create(
            [participants(thread_id=thread.pk, user_id=user_id) for user_id in user_ids],
            ignore_conflicts=True,
        )
    Thread.objects.using(alias).filter(kind="club").update(kind="group")
    Thread.objects.using(alias).filter(kind="market").update(kind="dm")


class Migration(migrations.Migration):
    dependencies = [
        ("messaging", "0002_thread_created_by"),
        ("accounts", "0005_update_majors_and_minors"),
        ("clubs", "0001_initial"),
        ("market", "0001_initial"),
    ]
    operations = [
        migrations.RunPython(preserve_conversations, migrations.RunPython.noop),
        migrations.RemoveField(model_name="thread", name="listing"),
        migrations.RemoveField(model_name="thread", name="club"),
        migrations.RemoveField(model_name="thread", name="inquiry"),
        migrations.AlterField(model_name="thread", name="kind", field=models.CharField(choices=[("dm", "Direct"), ("group", "Group")], max_length=6)),
    ]
