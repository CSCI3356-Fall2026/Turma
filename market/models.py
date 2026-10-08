from django.conf import settings
from django.db import models

from core.clock import now
from core.fmt import price_text
from core.ids import listing_id

CATEGORY_CHOICES = [(c, c) for c in ["Textbooks", "Furniture", "Bikes", "Tickets", "Electronics", "Other"]]
AREA_CHOICES = [(a, a) for a in ["Upper", "Lower", "Middle", "Newton", "Off-campus"]]


class Listing(models.Model):
    id = models.CharField(primary_key=True, max_length=40, default=listing_id)
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="listings")
    title = models.CharField(max_length=60)
    price = models.DecimalField(max_digits=7, decimal_places=2)
    price_suffix = models.CharField(max_length=20, blank=True, default="")  # "for 2"
    category = models.CharField(max_length=12, choices=CATEGORY_CHOICES)
    description = models.TextField(max_length=1000)
    spot = models.CharField(max_length=40)  # short location on tiles: "Walsh"
    area = models.CharField(max_length=12, choices=AREA_CHOICES)
    meetup_spot = models.CharField(max_length=80)  # "O’Neill Library lobby"
    gradient = models.CharField(max_length=3, default="g6")
    icon = models.CharField(max_length=20, default="bag")
    photo_count = models.PositiveIntegerField(default=1)  # placeholder gallery "1 / 3" when no uploads
    badge = models.CharField(max_length=30, blank=True, default="")  # "Must go Fri"
    status = models.CharField(max_length=10, choices=[("available", "Available"), ("sold", "Sold")], default="available")
    sold_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    saved_by = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="saved_listings")
    created_at = models.DateTimeField(default=now)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.title

    @property
    def is_sold(self) -> bool:
        return self.status == "sold"

    @property
    def price_label(self) -> str:
        return price_text(self.price)

    @property
    def inquiries(self) -> int:
        return self.threads.filter(kind="market").count()

    @property
    def photos_total(self) -> int:
        n = self.photos.count()
        return n or self.photo_count

    @property
    def photo_url(self) -> str:
        """First uploaded photo, else the demo photo, else "" (the page shows the gradient art)."""
        from core.seed_images import seed_image

        first = self.photos.first()
        return first.image.url if first else seed_image("listings", self.pk)


class ListingPhoto(models.Model):
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="photos")
    image = models.FileField(upload_to="listings/")
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order"]


class Rating(models.Model):
    from_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    to_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ratings_received")
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="ratings")
    stars = models.PositiveSmallIntegerField()
    created_at = models.DateTimeField(default=now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["from_user", "listing"], name="unique_rating")]
