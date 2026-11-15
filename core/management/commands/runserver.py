"""`runserver` that applies new migrations first.

Each teammate has their own db.sqlite3, which git doesn't share. When someone pulls code with new
tables or columns (for example the Clubs tables), their database is behind and those pages fail
with "no such table". This runs `migrate` before the server starts (and again after each code
reload, so a `git pull` while the server is running is picked up too). It does nothing when the
database is already up to date. Use `runserver --skip-migrate` to start without it.
"""

from django.contrib.staticfiles.management.commands.runserver import Command as StaticfilesRunserver
from django.core.management import call_command
from django.db import DEFAULT_DB_ALIAS, connections
from django.db.migrations.executor import MigrationExecutor


def pending_migrations() -> list:
    executor = MigrationExecutor(connections[DEFAULT_DB_ALIAS])
    return executor.migration_plan(executor.loader.graph.leaf_nodes())


class Command(StaticfilesRunserver):
    help = "Apply any new migrations, then start the development server."

    def add_arguments(self, parser):
        super().add_arguments(parser)
        parser.add_argument("--skip-migrate", action="store_true", help="Start without applying new migrations.")

    def inner_run(self, *args, **options):
        if not options.get("skip_migrate"):
            self.apply_migrations()
        super().inner_run(*args, **options)

    def apply_migrations(self) -> None:
        plan = pending_migrations()
        if not plan:
            return
        self.stdout.write(f"Your database is behind the code. Applying {len(plan)} new migration(s)…")
        call_command("migrate", interactive=False, verbosity=1)
