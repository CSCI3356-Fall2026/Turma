"""Track which unread messages were already covered by a throttled email (spec §8)."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("messaging", "0003_preserve_retired_conversations")]

    operations = [
        migrations.AddField(
            model_name="threadstate", name="last_emailed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
