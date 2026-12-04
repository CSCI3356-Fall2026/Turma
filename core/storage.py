"""DatabaseStorage: a Django storage backend that keeps uploaded files in the StoredFile table.

Used in production (see STORAGES in turma/settings.py) because Vercel can't write to disk. Model
FileFields don't change: they still store a name like "flyers/party.png", and file.url points at
/media/<name>, which core.views.media serves.
"""

import mimetypes
from urllib.parse import quote

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible


@deconstructible
class DatabaseStorage(Storage):
    def _model(self):
        from core.models import StoredFile  # imported lazily: storages load before apps are ready

        return StoredFile

    def _open(self, name, mode="rb"):
        row = self._model().objects.filter(name=name).only("content").first()
        if row is None:
            raise FileNotFoundError(name)
        f = ContentFile(bytes(row.content), name=name)
        return f

    def _save(self, name, content):
        if hasattr(content, "seek"):
            content.seek(0)
        data = b"".join(content.chunks()) if hasattr(content, "chunks") else content.read()
        ctype = getattr(content, "content_type", "") or mimetypes.guess_type(name)[0] or ""
        self._model().objects.create(name=name, content=data, content_type=ctype, size=len(data))
        return name

    def delete(self, name):
        if name:
            self._model().objects.filter(name=name).delete()

    def exists(self, name):
        return self._model().objects.filter(name=name).exists()

    def size(self, name):
        row = self._model().objects.filter(name=name).only("size").first()
        if row is None:
            raise FileNotFoundError(name)
        return row.size

    def url(self, name):
        return settings.MEDIA_URL + quote(name.replace("\\", "/"))

    def listdir(self, path):
        prefix = path.rstrip("/") + "/" if path else ""
        dirs, files = set(), []
        for n in self._model().objects.filter(name__startswith=prefix).values_list("name", flat=True):
            rest = n[len(prefix):]
            if "/" in rest:
                dirs.add(rest.split("/", 1)[0])
            else:
                files.append(rest)
        return sorted(dirs), sorted(files)
