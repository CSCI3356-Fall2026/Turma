from django.contrib import admin

from .models import Announcement, Club, JoinRequest, Membership, MembershipSpell


class MembershipInline(admin.TabularInline):
    model = Membership
    extra = 0


class MembershipSpellInline(admin.TabularInline):
    """Read-only: membership history is written by signals on Membership (clubs.models)."""
    model = MembershipSpell
    extra = 0
    fields = readonly_fields = ("user", "joined_at", "left_at")
    can_delete = False
    verbose_name_plural = "Membership history"

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Club)
class ClubAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "privacy", "created_at")
    search_fields = ("name",)
    inlines = [MembershipInline, MembershipSpellInline]


admin.site.register(JoinRequest)
admin.site.register(Announcement)
