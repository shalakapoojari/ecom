"""Notification logging and retry tracking models."""

from django.db import models
from django.utils import timezone
from apps.core.models import TimeStampedModel
from apps.orders.models import Order


class NotificationLog(TimeStampedModel):
    """Audit log and retry state for transactional emails."""

    class EventType(models.TextChoices):
        OTP_LOGIN = "OTP_LOGIN", "Login Verification OTP"
        ORDER_PLACED = "ORDER_PLACED", "Order Placed"
        ORDER_CONFIRMATION = "ORDER_CONFIRMATION", "Order Confirmation"
        ORDER_SHIPPED = "ORDER_SHIPPED", "Order Shipped"
        ORDER_DELIVERED = "ORDER_DELIVERED", "Order Delivered"
        ORDER_CANCELLED = "ORDER_CANCELLED", "Order Cancelled"
        ORDER_REFUNDED = "ORDER_REFUNDED", "Order Refunded"
        PAYMENT_FAILED = "PAYMENT_FAILED", "Payment Failed"
        NEW_PRODUCT = "NEW_PRODUCT", "New Product Launch"
        ABANDONED_CART = "ABANDONED_CART", "Abandoned Cart Reminder"
        PASSWORD_RESET = "PASSWORD_RESET", "Password Reset"
        OWNER_ALERT = "OWNER_ALERT", "Owner Alert"
        CONTACT_INQUIRY = "CONTACT_INQUIRY", "Contact Inquiry"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SENDING = "SENDING", "Sending"
        SENT = "SENT", "Sent"
        FAILED = "FAILED", "Failed"
        DEAD = "DEAD", "Dead Letter"

    recipient_email = models.EmailField(db_index=True)
    event_type = models.CharField(max_length=32, choices=EventType.choices, db_index=True)
    order = models.ForeignKey(
        Order,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
    )
    subject = models.CharField(max_length=255)
    body_text = models.TextField()
    body_html = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
    retry_count = models.PositiveSmallIntegerField(default=0)
    max_retries = models.PositiveSmallIntegerField(default=3)
    last_error = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    next_retry_at = models.DateTimeField(default=timezone.now, null=True, blank=True, db_index=True)
    idempotency_key = models.CharField(max_length=160, null=True, blank=True, unique=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "retry_count"]),
        ]

    def __str__(self) -> str:
        return f"{self.event_type} -> {self.recipient_email} [{self.status}]"
