"""Marketplace: listings students post to sell things on campus, their photos, and the listings
students save to come back to.

A listing belongs to its seller. Only the seller can change it; every rule lives in
market.services, never in views or templates. Every listing names a campus safe meetup spot
(core.constants.SAFE_SPOTS). Sold listings leave Browse but stay viewable (profiles link to them).
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from core.clock import now
from core.constants import SAFE_SPOTS
from core.ids import listing_id

CATEGORIES = ["Textbooks", "Furniture", "Bikes", "Tickets", "Electronics", "Other"]
CATEGORY_CHOICES = [(c, c) for c in CATEGORIES]
SPOT_CHOICES = [(s, s) for s in SAFE_SPOTS]
AVAILABLE, SOLD = "available", "sold"
STATUS_CHOICES = [(AVAILABLE, "Available"), (SOLD, "Sold")]


class Listing(models.Model):
    id = models.CharField(primary_key=True, max_length=40, default=listing_id)
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="listings")
    title = models.CharField(max_length=60)
    description = models.TextField(max_length=1000)
    price = models.DecimalField(max_digits=7, decimal_places=2)  # 0 = Free
    price_suffix = models.CharField(max_length=20, blank=True, default="")  # "for 2"
    category = models.CharField(max_length=12, choices=CATEGORY_CHOICES)
    meetup_spot = models.CharField(max_length=60, choices=SPOT_CHOICES)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=AVAILABLE)
    # "Who bought it?": a Turma student, or None for "Someone not on Turma" (or not sold yet).
    sold_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    sold_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=now)
    updated_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["status", "-created_at"], name="listing_status_new_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(price__gte=0), name="listing_price_not_negative"),
            models.CheckConstraint(condition=Q(category__in=CATEGORIES), name="listing_category_known"),
            models.CheckConstraint(condition=Q(status__in=[AVAILABLE, SOLD]), name="listing_status_known"),
            # Available listings have no buyer or sale time; sold ones always have a sale time.
            models.CheckConstraint(
                condition=Q(status=AVAILABLE, sold_to__isnull=True, sold_at__isnull=True)
                | Q(status=SOLD, sold_at__isnull=False),
                name="listing_sold_fields_match_status",
            ),
            models.CheckConstraint(condition=~Q(sold_to=F("seller")), name="listing_not_sold_to_seller"),
        ]

    def __str__(self) -> str:
        return self.title

    @property
    def is_sold(self) -> bool:
        return self.status == SOLD

    @property
    def is_free(self) -> bool:
        return self.price == 0

    @property
    def cover_url(self) -> str:
        """The first photo's URL, or "" (the frontend then shows category art)."""
        photos = list(self.photos.all())  # uses prefetched photos when services loaded them
        return photos[0].image.url if photos else ""


class ListingPhoto(models.Model):
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="photos")
    image = models.FileField(upload_to="listings/")
    order = models.PositiveSmallIntegerField(default=0)  # 0 = the cover

    class Meta:
        ordering = ["order", "pk"]

    def __str__(self) -> str:
        return f"Photo {self.order} of {self.listing}"


class SavedListing(models.Model):
    """A student saved a listing to come back to (shown on their own profile, never to others).
    Saves stay when the listing sells, so it shows as sold; deleting either side removes them."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_listings")
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="saves")
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["user", "listing"], name="unique_saved_listing")]

    def __str__(self) -> str:
        return f"{self.user} saved {self.listing}"
