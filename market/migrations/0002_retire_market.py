"""Drop retired market data after conversations have been detached."""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("market", "0001_initial"), ("messaging", "0003_preserve_retired_conversations")]
    operations = [migrations.DeleteModel(name=name) for name in (
        "ListingPhoto", "Rating", "Listing",
    )]
