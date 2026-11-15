from django.contrib import admin

from .models import Announcement, Club, JoinRequest, Membership


class MembershipInline(admin.TabularInline):
    model = Membership
    extra = 0


@admin.register(Club)
class ClubAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "privacy", "created_at")
    search_fields = ("name",)
    inlines = [MembershipInline]


admin.site.register(JoinRequest)
admin.site.register(Announcement)
