from django.contrib import admin

from .models import Listing, ListingPhoto


class PhotoInline(admin.TabularInline):
    model = ListingPhoto
    extra = 0


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ("title", "seller", "price", "category", "status", "created_at")
    list_filter = ("status", "category")
    search_fields = ("title", "description", "seller__name")
    inlines = [PhotoInline]
