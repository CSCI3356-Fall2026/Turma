"""Remove message snippets from notifications created before the privacy rule (spec §8).

Message notifications used to read 'Dana: “text of the message”'. They are rewritten to the form
new ones use: 'Dana L. sent you a message' (direct) or 'Dana L. sent a message in <group>'.
The snippet is gone for good, so reversing this migration leaves the safe text in place.
"""
from django.db import migrations


def safe_text(notice) -> str:
    actor = notice.actor
    if actor is None:
        return "You have a new message"
    thread = notice.thread
    if thread is not None and thread.kind == "group" and thread.name:
        return f"{actor.name} sent a message in {thread.name}"
    return f"{actor.name} sent you a message"


def forwards(apps, schema_editor):
    Notification = apps.get_model("accounts", "Notification")
    notices = Notification.objects.using(schema_editor.connection.alias)
    for notice in notices.filter(kind="message").select_related("actor", "thread").iterator():
        text = safe_text(notice)
        if notice.text != text:
            notices.filter(pk=notice.pk).update(text=text)


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0007_notification_channels"),
        ("messaging", "0004_threadstate_last_emailed_at"),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
