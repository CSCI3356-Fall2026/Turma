from django.contrib import admin

from .models import RSVP, Event, WaitlistEntry


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("title", "start", "location", "created_by", "host_club_id", "visibility", "capacity")
    list_filter = ("visibility",)
    search_fields = ("title", "location", "description")


admin.site.register(RSVP)
admin.site.register(WaitlistEntry)
