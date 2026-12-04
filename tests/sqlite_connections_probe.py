"""Exercise real SQLite file locks outside Django's shared-memory test database."""

import os
from pathlib import Path
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from threading import Barrier, local
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.pop("DATABASE_URL", None)
os.environ["DJANGO_SETTINGS_MODULE"] = "turma.settings"
from django.conf import settings

database_dir = tempfile.TemporaryDirectory(prefix="turma-connections-locks-")
settings.DATABASES["default"]["NAME"] = str(Path(database_dir.name) / "db.sqlite3")
settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

import django
django.setup()
from django.core.management import call_command
from django.db import close_old_connections, connections
from accounts import services as acc
from accounts.models import Connection, User


class SQLiteLocks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        call_command("migrate", verbosity=0, stdout=StringIO())

    def setUp(self):
        User.objects.all().delete()
        self.users = [User.objects.create(
            id=pk, username=pk, name=pk, email=f"{pk}@bc.edu",
            notify_connection_requests="in_app",
        ) for pk in ("a", "b", "c", "d")]

    def overlap(self, operations, gate):
        barrier = Barrier(2)
        called = local()
        original = getattr(acc, gate)

        def synchronized(*args, **kwargs):
            result = original(*args, **kwargs)
            if not getattr(called, "once", False):
                called.once = True
                barrier.wait(timeout=10)
            return result

        def worker(operation):
            close_old_connections()
            try:
                return operation()
            finally:
                connections.close_all()

        with patch.object(acc, gate, synchronized), ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker, operation) for operation in operations]
            return [future.result(timeout=20) for future in futures]

    def test_different_pairs_can_request_concurrently(self):
        a, b, c, d = self.users
        self.overlap([lambda: acc.request_connection(a, b), lambda: acc.request_connection(c, d)], "relation")
        self.assertEqual(Connection.objects.count(), 2)

    def test_repeat_request_creates_one_row(self):
        a, b, _, _ = self.users
        rows = self.overlap([lambda: acc.request_connection(a, b), lambda: acc.request_connection(a, b)], "relation")
        self.assertEqual(rows[0].pk, rows[1].pk)
        self.assertEqual(Connection.objects.count(), 1)

    def test_crossed_requests_resolve_one_accepted_connection(self):
        a, b, _, _ = self.users
        self.overlap([lambda: acc.request_connection(a, b), lambda: acc.request_connection(b, a)], "relation")
        self.assertEqual(Connection.objects.count(), 1)
        self.assertEqual(Connection.objects.get().status, "accepted")

    def test_different_pairs_can_accept_concurrently(self):
        a, b, c, d = self.users
        first = acc.request_connection(a, b)
        second = acc.request_connection(c, d)
        self.overlap([lambda: acc.accept_connection(b, first), lambda: acc.accept_connection(d, second)], "blocked_ids")
        self.assertEqual(Connection.objects.filter(status="accepted").count(), 2)


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        connections.close_all()
        database_dir.cleanup()
