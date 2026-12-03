from django.db import models


class StoredFile(models.Model):
    """An uploaded file (event flyer, profile/club photo, listing photo) kept in the database.

    Production runs on Vercel, where the server's disk is read-only and wiped between requests, so
    uploads can't live in media/. core.storage.DatabaseStorage saves them here instead, and
    core.views.media serves them at /media/<name>.
    """

    name = models.CharField(max_length=255, unique=True)
    content = models.BinaryField()
    content_type = models.CharField(max_length=100, blank=True)
    size = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.name
