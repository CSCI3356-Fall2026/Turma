"""python manage.py check_listings

Lists the listings that the marketplace item checker (market/moderation.py) would refuse today:
ones posted before the checker existed, or before a rule was added. It only reports them. Nothing
is changed or deleted, so a person decides what to do (for example, delete it in /admin).
"""

from django.core.management.base import BaseCommand

from market.models import Listing
from market.moderation import check


class Command(BaseCommand):
    help = "List marketplace listings that break the item rules (read-only)."

    def add_arguments(self, parser):
        parser.add_argument("--include-sold", action="store_true", help="Also check sold listings.")

    def handle(self, *args, **options):
        qs = Listing.objects.select_related("seller").order_by("-created_at")
        if not options["include_sold"]:
            qs = qs.filter(status="available")
        found = 0
        for item in qs.iterator():
            problem = check({"title": item.title, "description": item.description, "price_suffix": item.price_suffix})
            if problem:
                found += 1
                self.stdout.write(f"{item.pk}  “{item.title}” by {item.seller.name}: {problem.reason} "
                                  f"(found “{problem.word}” in {problem.field.replace('_', ' ')})")
        if found:
            self.stdout.write(self.style.WARNING(f"{found} listing{'s break' if found != 1 else ' breaks'} the item rules."))
        else:
            self.stdout.write(self.style.SUCCESS("Every listing follows the item rules."))
