from django.contrib import admin
from apps.payments.models import Payment, WebhookEvent


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("order", "razorpay_order_id", "razorpay_payment_id", "amount", "status", "attempt_number", "created_at")
    list_filter = ("status",)


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = ("event_id", "event_type", "signature_verified", "processed", "created_at")
    list_filter = ("event_type", "signature_verified", "processed")
