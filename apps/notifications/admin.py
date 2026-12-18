from django.contrib import admin
from apps.notifications.models import NotificationLog


@admin.register(NotificationLog)
class NotificationLogAdmin(admin.ModelAdmin):
    list_display = ("event_type", "recipient_email", "order", "status", "retry_count", "sent_at", "created_at")
    list_filter = ("event_type", "status")
