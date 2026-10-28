from django.contrib import admin

from .models import EmailLog


@admin.register(EmailLog)
class EmailLogAdmin(admin.ModelAdmin):
    """Notification email delivery: filter by Failed to see what isn't getting through (spec §8)."""

    list_display = ("created_at", "to", "subject", "status", "attempts", "last_error", "sent_at")
    list_filter = ("status",)
    search_fields = ("to", "subject")
    readonly_fields = ("to", "subject", "body", "created_at", "claimed_at", "sent_at", "attempts", "last_error")
    actions = ["retry_now"]

    @admin.action(description="Retry selected emails now")
    def retry_now(self, request, queryset):
        from accounts.services import EMAIL_MAX_ATTEMPTS, deliver_email

        queryset.filter(status=EmailLog.FAILED, attempts__gte=EMAIL_MAX_ATTEMPTS).update(attempts=EMAIL_MAX_ATTEMPTS - 1)
        sent = sum(deliver_email(pk) for pk in queryset.values_list("pk", flat=True))
        self.message_user(request, f"Sent {sent} of {queryset.count()} selected emails.")
