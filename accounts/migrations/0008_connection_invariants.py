"""Keep one relationship per unordered pair, preferring an existing accepted row.

Duplicate/self rows are invalid historical data. Their cleanup cannot be reversed;
reversing the migration restores the old constraints without recreating bad rows.
"""

from django.db import migrations, models
from django.db.models.functions import Greatest, Least


def clean_pairs(apps, schema_editor):
    Connection = apps.get_model("accounts", "Connection")
    rows = Connection.objects.using(schema_editor.connection.alias)
    seen = set()
    # 'accepted' sorts before 'pending'; retain the oldest row within a status.
    for row in rows.order_by("status", "created_at", "pk").iterator():
        pair = tuple(sorted((row.from_user_id, row.to_user_id)))
        if pair[0] == pair[1] or pair in seen:
            rows.filter(pk=row.pk).delete()
        else:
            seen.add(pair)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0007_notification_channels")]

    operations = [
        migrations.RunPython(clean_pairs, migrations.RunPython.noop),
        migrations.RemoveConstraint(model_name="connection", name="unique_connection_pair"),
        migrations.AddConstraint(
            model_name="connection",
            constraint=models.UniqueConstraint(
                Least("from_user_id", "to_user_id"), Greatest("from_user_id", "to_user_id"),
                name="unique_connection_pair",
            ),
        ),
        migrations.AddConstraint(
            model_name="connection",
            constraint=models.CheckConstraint(
                condition=~models.Q(from_user=models.F("to_user")), name="connection_not_self",
            ),
        ),
    ]
