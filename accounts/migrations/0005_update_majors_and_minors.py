"""Tidy stored majors/minors after the list moved to BC's real programs (core/constants.py).

Only values that no longer exist are touched; the sets below are frozen on purpose so this keeps
doing the same thing even after the live lists change again.
"""

from django.db import migrations

# "Data Science" is a minor at BC, not a major, so nobody can keep it as a major.
MAJOR_NO_LONGER_OFFERED = {"Data Science": "Undeclared"}
# These used to be selectable as minors only because minors were copied from the majors list.
MINOR_NO_LONGER_OFFERED = {"Nursing", "Psychology", "Political Science", "Undeclared"}


def forwards(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    for u in User.objects.all().only("pk", "major", "second_major", "minor"):
        fields = {}
        if u.major in MAJOR_NO_LONGER_OFFERED:
            fields["major"] = MAJOR_NO_LONGER_OFFERED[u.major]
        if u.second_major in MAJOR_NO_LONGER_OFFERED:
            fields["second_major"] = ""
        if u.minor in MINOR_NO_LONGER_OFFERED:
            fields["minor"] = ""
        if fields:
            User.objects.filter(pk=u.pk).update(**fields)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0004_upgrade_interest_vocabulary")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
