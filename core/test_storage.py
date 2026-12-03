"""DatabaseStorage (production uploads): event flyers save to the database and show at /media/."""
import base64

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from core.models import StoredFile
from events.models import Event
from events.tests import FETCH, EventTestBase, form

DB_STORAGES = {
    "default": {"BACKEND": "core.storage.DatabaseStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


# Two tiny valid 1x1 PNGs (red and blue).
RED = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC")
BLUE = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYPgPAAEDAQAIicLsAAAAAElFTkSuQmCC")


def png(color="red"):
    return RED if color == "red" else BLUE


@override_settings(STORAGES=DB_STORAGES)
class DatabaseStorageTests(EventTestBase):
    def test_flyer_upload_is_stored_and_served(self):
        self.client.force_login(self.host)
        flyer = SimpleUploadedFile("party.png", png(), content_type="image/png")
        r = self.client.post("/events/create", form(flyer=flyer), **FETCH)
        self.assertEqual(r.status_code, 200, r.content)
        ev = Event.objects.get()
        self.assertTrue(StoredFile.objects.filter(name=ev.flyer.name).exists())

        r = self.client.get(ev.flyer.url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/png")
        self.assertEqual(r.content, png())

        # Replacing the flyer removes the old file; deleting the event removes the new one.
        old = ev.flyer.name
        r = self.client.post(f"/events/{ev.pk}/edit", form(flyer=SimpleUploadedFile("new.png", png("blue"), content_type="image/png")), **FETCH)
        self.assertEqual(r.status_code, 200, r.content)
        ev.refresh_from_db()
        self.assertFalse(StoredFile.objects.filter(name=old).exists())
        self.client.post(f"/events/{ev.pk}/delete", **FETCH)
        self.assertEqual(StoredFile.objects.count(), 0)

    def test_missing_and_non_image_files(self):
        self.client.force_login(self.host)
        self.assertEqual(self.client.get("/media/flyers/nope.png").status_code, 404)
        StoredFile.objects.create(name="flyers/x.html", content=b"<script>", content_type="text/html")
        r = self.client.get("/media/flyers/x.html")
        self.assertEqual(r["Content-Type"], "application/octet-stream")
        self.assertEqual(r["Content-Disposition"], "attachment")
