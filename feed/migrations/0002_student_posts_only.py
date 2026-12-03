"""Detach student posts, including event-linked posts, before deleting features.

Club-only posts are intentionally discarded; restore a backup to recover them.
"""
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def discard_club_only_posts(apps, schema_editor):
    apps.get_model("feed", "Post").objects.using(schema_editor.connection.alias).filter(author_user__isnull=True).delete()

    # Flush deferred foreign-key checks before this migration alters Post.
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("SET CONSTRAINTS ALL IMMEDIATE")


class Migration(migrations.Migration):
    dependencies = [
        ("feed", "0001_initial"),
        ("accounts", "0005_update_majors_and_minors"),
        ("messaging", "0003_preserve_retired_conversations"),
    ]
    operations = [
        migrations.RunPython(discard_club_only_posts, migrations.RunPython.noop),
        *[migrations.RemoveField(model_name="post", name=name) for name in (
            "author_club", "club", "club_tags", "event", "officer_post",
            "pinned", "announcement", "feed_hidden",
        )],
        migrations.AlterField(model_name="post", name="author_user", field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="posts", to=settings.AUTH_USER_MODEL)),
    ]
