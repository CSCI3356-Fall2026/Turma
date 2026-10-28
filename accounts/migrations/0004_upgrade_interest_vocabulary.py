"""Move stored interests from the old 13-item list to the new vocabulary (core/interests.py).

Touches users, clubs and post tags. The mapping is frozen here on purpose: this migration must keep
doing the same thing even after the live vocabulary changes again.
"""

from django.db import migrations

OLD_TO_NEW = {
    "Live music": "Music", "CS": "Coding", "Data science": "AI", "Theatre": "Theater",
    "Service": "Volunteering", "Ski": "Outdoors", "Pre-med": "Medicine",
    # unchanged names: Running, Finance, Photography, Intramurals, Entrepreneurship, Sports
}


def upgrade(values):
    out = []
    for v in values or []:
        v = OLD_TO_NEW.get(v, v)
        if v not in out:
            out.append(v)
    return out


def forwards(apps, schema_editor):
    for app, model, field in (("accounts", "User", "interests"), ("clubs", "Club", "interests"), ("feed", "Post", "interest_tags")):
        Model = apps.get_model(app, model)
        for obj in Model.objects.all().only("pk", field):
            old = getattr(obj, field)
            new = upgrade(old)
            if new != old:
                Model.objects.filter(pk=obj.pk).update(**{field: new})


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0003_alter_user_privacy_bio_interests_and_more"),
        ("clubs", "0001_initial"),
        ("feed", "0001_initial"),
    ]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
