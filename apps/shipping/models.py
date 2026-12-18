"""In-house shipment and tracking event history models."""

from django.conf import settings
from django.db import models
from django.utils import timezone
from apps.core.models import TimeStampedModel
from apps.orders.models import Order


class Shipment(TimeStampedModel):
    """Courier shipment details for an order."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PACKED = "PACKED", "Packed"
        SHIPPED = "SHIPPED", "Shipped"
        IN_TRANSIT = "IN_TRANSIT", "In Transit"
        OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY", "Out for Delivery"
        DELIVERED = "DELIVERED", "Delivered"
        CANCELLED = "CANCELLED", "Cancelled"

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="shipments")
    courier_name = models.CharField(max_length=120)
    tracking_number = models.CharField(max_length=120, db_index=True)
    tracking_url = models.URLField(blank=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.PENDING, db_index=True)
    shipped_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.order.order_number} | {self.courier_name} - {self.tracking_number}"


class ShipmentEvent(TimeStampedModel):
    """Tracking history milestone for a shipment."""

    shipment = models.ForeignKey(Shipment, on_delete=models.CASCADE, related_name="events")
    status = models.CharField(max_length=24, choices=Shipment.Status.choices)
    location = models.CharField(max_length=150, blank=True)
    description = models.CharField(max_length=255)
    occurred_at = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-occurred_at", "-created_at"]

    def __str__(self) -> str:
        return f"{self.shipment.tracking_number}: {self.status}"
